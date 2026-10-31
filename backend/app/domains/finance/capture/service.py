"""Capture service: phone ingest and the human review queue.

v1 capture is phone-only: the paired Android device uploads filtered bank/UPI app
notifications and opt-in bank SMS, which run through the shared evidence-first
pipeline. This module owns the device batch seam and the human decisions over
staged candidates. Nothing here exposes raw message bodies; review rows carry the
evidence header (sender, subject, received time) only.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from app.domains.finance.capture.schemas import (
    AcceptCandidateResponse,
    DeviceCaptureBatch,
    DeviceIngestReport,
    ReviewCandidateResponse,
)
from app.domains.finance.models import FinanceHead

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _truncate_error(reason: str | None) -> str:
    return (reason or "")[:240]


async def _get_or_create_cursor(
    db: AsyncSession, user_id: str, source: str = "phone"
) -> FinanceImportCursor:
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == source,
        )
    )
    cursor = result.scalar_one_or_none()
    if cursor is None:
        cursor = FinanceImportCursor(user_id=user_id, source=source)
        db.add(cursor)
        await db.flush()
    return cursor


# --- Android device ingest ----------------------------------------------------

DEVICE_BATCH_MAX_ITEMS = 25  # mirrors DeviceCaptureBatch.items max_length


def _device_received_at(posted_at_ms: int) -> datetime:
    """Device epoch milliseconds → naive UTC, the schema's timestamp convention."""
    return datetime.fromtimestamp(posted_at_ms / 1000, tz=UTC).replace(tzinfo=None)


async def ingest_device_batch(
    db: AsyncSession, user_id: str, batch: DeviceCaptureBatch
) -> DeviceIngestReport:
    """Store and process one filtered upload from a paired device.

    The device is already authenticated and owner-scoped by the route. This
    function owns the per-batch cap, the per-item idempotency (the pipeline's
    source-record identity), and the import cursor for the ``phone``/``sms``
    source. A single bad item never strands the batch; raw evidence and the
    parser output are the same as every other capture path, so re-parsing after a
    parser upgrade sees the same rows.
    """
    if len(batch.items) > DEVICE_BATCH_MAX_ITEMS:
        raise ValueError(f"A capture batch holds at most {DEVICE_BATCH_MAX_ITEMS} items.")

    now = _utcnow()
    cursor = await _get_or_create_cursor(db, user_id, batch.source)
    report = DeviceIngestReport(
        accepted=0,
        duplicates=0,
        staged=0,
        posted=0,
        merged=0,
        ignored=0,
        parse_failed=0,
        failed=0,
    )
    newest: datetime | None = None
    for item in batch.items:
        received_at = _device_received_at(item.posted_at_ms)
        capture = pipeline.RawCapture(
            source=batch.source,
            external_message_id=item.external_id,
            sender=item.sender,
            subject=item.title,
            body=item.body,
            received_at=received_at,
        )
        try:
            outcome = await pipeline.ingest_device_capture(
                db, user_id, capture, imported_history=item.stage_only
            )
        except Exception:  # noqa: BLE001 — one bad item never strands the batch
            logger.exception(
                "finance device capture failed user=%s source=%s item=%s",
                user_id,
                batch.source,
                item.external_id,
            )
            report.failed += 1
            continue
        if newest is None or received_at > newest:
            newest = received_at
        if outcome.duplicate:
            report.duplicates += 1
            continue
        report.accepted += 1
        if outcome.status == pipeline.AUTO_POSTED:
            report.posted += 1
        elif outcome.status == pipeline.MERGED:
            report.merged += 1
        elif outcome.status == pipeline.STAGED:
            report.staged += 1
        elif outcome.status == "ignored":
            report.ignored += 1
        else:
            report.parse_failed += 1

    cursor.last_attempt_at = now
    if newest is not None:
        cursor.watermark = str(int(newest.replace(tzinfo=UTC).timestamp() * 1000))
        cursor.last_synced_at = now
    cursor.last_error = (
        _truncate_error(f"{report.failed} of {len(batch.items)} captures failed")
        if report.failed
        else None
    )
    await db.flush()
    logger.info(
        "finance device capture user=%s source=%s accepted=%d staged=%d posted=%d "
        "merged=%d ignored=%d duplicates=%d failed=%d",
        user_id,
        batch.source,
        report.accepted,
        report.staged,
        report.posted,
        report.merged,
        report.ignored,
        report.duplicates,
        report.failed,
    )
    return report


# --- Review queue -------------------------------------------------------------


async def _head_names(
    db: AsyncSession, user_id: str, candidates: list[FinanceCaptureCandidate]
) -> dict[str, str]:
    head_ids = {
        candidate.suggested_head_id for candidate in candidates if candidate.suggested_head_id
    }
    if not head_ids:
        return {}
    result = await db.execute(
        select(FinanceHead.id, FinanceHead.name).where(
            FinanceHead.user_id == user_id, FinanceHead.id.in_(head_ids)
        )
    )
    return {row[0]: row[1] for row in result.all()}


def _candidate_response(
    candidate: FinanceCaptureCandidate,
    source: FinanceSourceRecord | None,
    head_name: str | None,
) -> ReviewCandidateResponse:
    return ReviewCandidateResponse(
        id=candidate.id,
        source=candidate.source,
        status=candidate.status,
        kind=candidate.kind,
        amount_minor=candidate.amount_minor,
        direction=candidate.direction,
        merchant=candidate.merchant,
        occurred_on=candidate.occurred_on,
        account_last4=candidate.account_last4,
        reference_id=candidate.reference_id,
        parser_version=candidate.parser_version,
        suggested_head_id=candidate.suggested_head_id,
        suggested_head_name=head_name,
        sender=source.sender if source is not None else None,
        subject=source.subject if source is not None else None,
        received_at=source.received_at if source is not None else None,
        note=candidate.note,
        created_at=candidate.created_at,
    )


async def list_review(db: AsyncSession, user_id: str) -> list[ReviewCandidateResponse]:
    """The staged review queue with each row's evidence header."""
    rows = await pipeline.list_staged_candidates(db, user_id)
    candidates = [candidate for candidate, _source in rows]
    names = await _head_names(db, user_id, candidates)
    return [
        _candidate_response(candidate, source, names.get(candidate.suggested_head_id))
        for candidate, source in rows
    ]


async def accept_review(
    db: AsyncSession,
    user_id: str,
    candidate_id: str,
    *,
    head_id: str | None = None,
    head_name: str | None = None,
    direction: str | None = None,
) -> AcceptCandidateResponse:
    candidate, transaction = await pipeline.accept_candidate(
        db,
        user_id,
        candidate_id,
        head_id=head_id,
        head_name=head_name,
        direction=direction,
    )
    source = await db.get(FinanceSourceRecord, candidate.source_record_id)
    names = await _head_names(db, user_id, [candidate])
    serialized_transaction = None
    if transaction is not None:
        serialized = await finance_service.serialize_transactions(db, user_id, [transaction])
        serialized_transaction = serialized[0] if serialized else None
    return AcceptCandidateResponse(
        candidate=_candidate_response(candidate, source, names.get(candidate.suggested_head_id)),
        transaction=serialized_transaction,
    )


async def ignore_review(
    db: AsyncSession, user_id: str, candidate_id: str
) -> ReviewCandidateResponse:
    candidate = await pipeline.ignore_candidate(db, user_id, candidate_id)
    source = await db.get(FinanceSourceRecord, candidate.source_record_id)
    names = await _head_names(db, user_id, [candidate])
    return _candidate_response(candidate, source, names.get(candidate.suggested_head_id))
