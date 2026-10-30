"""Capture service: the separate Gmail connection, the sync pass and review queue.

The connection is a *separate* Google grant from Calendar (ADR-0055): same
OAuth client, only ``gmail.readonly``, its own encrypted refresh token and its
own callback. This module owns the lifecycle (connect/status/reauth/disconnect),
the watermark-driven scheduler pass, and the human decisions over staged
candidates. Network reads happen outside the SQLite write transaction: the pass
commits the in-flight read, fetches, then writes and commits once.

Nothing here exposes raw message bodies. Review rows carry the evidence header
(sender, subject, received time) only.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.domains.finance import service as finance_service
from app.domains.finance.capture import mail_client, pipeline
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceMailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.capture.schemas import (
    AcceptCandidateResponse,
    DeviceCaptureBatch,
    DeviceIngestReport,
    MailConnectionStatus,
    ReviewCandidateResponse,
)
from app.domains.finance.models import FinanceHead

logger = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"
CAPTURE_LABEL = "Jarvis/Finance"
OAUTH_STATE_TTL = timedelta(minutes=5)
_OAUTH_STATE_PURPOSE = "finance_gmail_oauth_state"


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _truncate_error(reason: str | None) -> str:
    return (reason or "")[:240]


# --- OAuth state (CSRF) -------------------------------------------------------


def make_oauth_state(user_id: str) -> str:
    """Signed short-lived state for the finance Gmail grant (Calendar untouched)."""
    payload = {
        "sub": user_id,
        "purpose": _OAUTH_STATE_PURPOSE,
        "exp": datetime.now(UTC) + OAUTH_STATE_TTL,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def verify_oauth_state(state: str) -> str:
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ValueError(f"invalid oauth state: {exc}") from exc
    if payload.get("purpose") != _OAUTH_STATE_PURPOSE:
        raise ValueError("oauth state purpose mismatch")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ValueError("oauth state missing sub")
    return sub


# --- Connection lifecycle -----------------------------------------------------


async def get_connection(db: AsyncSession, user_id: str) -> FinanceMailConnection | None:
    result = await db.execute(
        select(FinanceMailConnection).where(FinanceMailConnection.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def _get_or_create_cursor(
    db: AsyncSession, user_id: str, source: str = GMAIL_SOURCE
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


async def get_status(db: AsyncSession, user_id: str) -> MailConnectionStatus:
    conn = await get_connection(db, user_id)
    if conn is None:
        return MailConnectionStatus(
            status="disconnected",
            label=CAPTURE_LABEL,
            setup_hint=(
                "Connect Gmail to capture transaction alerts. Jarvis reads only the "
                f"'{CAPTURE_LABEL}' label with read-only access."
            ),
        )
    hint = None
    if conn.status == "active" and conn.last_synced_at is None:
        hint = (
            "Create a Gmail filter that applies the label "
            f"'{conn.label}' to your bank and card transaction alerts, then the next "
            "sync will pick them up."
        )
    return MailConnectionStatus(
        status=conn.status,
        email=conn.email,
        label=conn.label,
        last_synced_at=conn.last_synced_at,
        last_error=conn.last_sync_error,
        setup_hint=hint,
    )


async def connect(db: AsyncSession, user_id: str, code: str) -> FinanceMailConnection:
    """Exchange the OAuth code for an encrypted finance-only Gmail connection."""
    creds = mail_client.exchange_code(code)
    refresh_token = creds.refresh_token
    if not refresh_token:
        raise ValueError("Google did not return a refresh_token")
    email = mail_client.fetch_account_email(creds)
    now = _utcnow()

    # A reconnect replaces the previous grant and its raw evidence; canonical
    # transactions the owner already reviewed stay (ADR-0055 disconnect rule).
    await _delete_capture_state(db, user_id)
    connection = FinanceMailConnection(
        user_id=user_id,
        email=email or "",
        refresh_token_encrypted=encrypt_secret(refresh_token),
        scopes=" ".join(getattr(creds, "scopes", None) or mail_client.GMAIL_SCOPES),
        label=CAPTURE_LABEL,
        status="active",
        connected_at=now,
    )
    db.add(connection)
    await db.flush()
    write_effect(EffectResource.finance)
    logger.info("finance gmail connected user=%s", user_id)
    return connection


async def disconnect(db: AsyncSession, user_id: str) -> None:
    """Delete the credential, cursors and raw evidence; keep canonical ledger rows."""
    await _delete_capture_state(db, user_id)
    write_effect(EffectResource.finance)
    logger.info("finance gmail disconnected user=%s", user_id)


async def _delete_capture_state(db: AsyncSession, user_id: str) -> None:
    await db.execute(
        delete(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == user_id)
    )
    await db.execute(delete(FinanceSourceRecord).where(FinanceSourceRecord.user_id == user_id))
    await db.execute(
        delete(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == GMAIL_SOURCE,
        )
    )
    await db.execute(delete(FinanceMailConnection).where(FinanceMailConnection.user_id == user_id))


async def _flip_to_reauth_required(db: AsyncSession, user_id: str, reason: str) -> None:
    conn = await get_connection(db, user_id)
    if conn is None:
        return
    conn.status = "reauth_required"
    conn.last_sync_error = _truncate_error(reason)
    await db.flush()
    logger.warning("finance gmail reauth_required user=%s", user_id)


async def _record_sync_error(db: AsyncSession, user_id: str, reason: str) -> None:
    conn = await get_connection(db, user_id)
    cursor = await _get_or_create_cursor(db, user_id)
    truncated = _truncate_error(reason)
    cursor.last_error = truncated
    cursor.last_attempt_at = _utcnow()
    if conn is not None:
        conn.last_sync_error = truncated
    await db.flush()


# --- The sync pass ------------------------------------------------------------


@dataclass
class SyncReport:
    status: str
    messages: int = 0
    staged: int = 0
    posted: int = 0
    merged: int = 0
    ignored: int = 0
    parse_failed: int = 0
    failed: int = 0
    error: str | None = None
    full_resync: bool = False


async def sync_user(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=mail_client.fetch_new_emails,
) -> SyncReport:
    """One capped, watermark-driven Gmail pass for one owner.

    The network read happens after the in-flight transaction is committed and
    before any capture write, so the SQLite writer is never held across network
    I/O. A crashed pass leaves the cursor untouched; the source-record identity
    makes the replay idempotent.
    """
    conn = await get_connection(db, user_id)
    if conn is None:
        return SyncReport(status="disconnected")
    if conn.status != "active":
        return SyncReport(status=conn.status, error=conn.last_sync_error)

    try:
        token = decrypt_secret(conn.refresh_token_encrypted)
    except Exception as exc:  # noqa: BLE001 — a rotated JWT secret must re-auth, not crash
        logger.exception("finance gmail token decrypt failed user=%s", user_id)
        await _flip_to_reauth_required(
            db, user_id, "Stored Gmail token cannot be decrypted; reconnect Gmail."
        )
        await db.commit()
        return SyncReport(status="reauth_required", error=_truncate_error(str(exc)))
    cursor = await _get_or_create_cursor(db, user_id)
    label = conn.label
    watermark = cursor.watermark
    conn_id = conn.id

    cursor.last_attempt_at = _utcnow()
    await db.flush()
    await db.commit()

    try:
        result = await asyncio.to_thread(fetcher, token, label, watermark)
    except mail_client.GmailReauthRequired as exc:
        await _flip_to_reauth_required(db, user_id, str(exc))
        await db.commit()
        return SyncReport(status="reauth_required", error=_truncate_error(str(exc)))
    except mail_client.GmailLabelMissingError as exc:
        await _record_sync_error(db, user_id, str(exc))
        await db.commit()
        return SyncReport(status="setup_required", error=_truncate_error(str(exc)))
    except mail_client.GmailCaptureError as exc:
        await _record_sync_error(db, user_id, str(exc))
        await db.commit()
        return SyncReport(status="failed", error=_truncate_error(str(exc)))
    except Exception as exc:  # noqa: BLE001 — a pass must never crash the scheduler
        logger.exception("finance gmail sync failed user=%s", user_id)
        await _record_sync_error(db, user_id, f"{type(exc).__name__}: {exc}")
        await db.commit()
        return SyncReport(status="failed", error=_truncate_error(str(exc)))

    conn = await db.get(FinanceMailConnection, conn_id)
    if conn is None:
        return SyncReport(status="disconnected")
    cursor = await _get_or_create_cursor(db, user_id)

    report = SyncReport(
        status="synced", messages=len(result.emails), full_resync=result.full_resync
    )
    for email in result.emails:
        try:
            # A savepoint per message: an IntegrityError in one message rolls back
            # only its own write, leaving the session usable for the rest of the pass.
            async with db.begin_nested():
                outcome = await pipeline.ingest_email(db, user_id, email)
        except Exception:  # noqa: BLE001 — one bad message never strands the pass
            logger.exception(
                "finance capture ingest failed user=%s message=%s",
                user_id,
                email.message_id,
            )
            report.failed += 1
            continue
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

    now = _utcnow()
    if result.watermark:
        cursor.watermark = result.watermark
    cursor.last_synced_at = now
    cursor.last_error = None
    conn.last_synced_at = now
    conn.last_sync_error = None
    await db.flush()
    await db.commit()
    logger.info(
        "finance gmail sync user=%s messages=%d posted=%d staged=%d merged=%d ignored=%d",
        user_id,
        report.messages,
        report.posted,
        report.staged,
        report.merged,
        report.ignored,
    )
    return report


async def sync_all_connections() -> dict[str, int]:
    """Scheduler target: run one capped pass for every active connection."""
    from app.core.db import async_session

    async with async_session() as db:
        result = await db.execute(
            select(FinanceMailConnection.user_id).where(FinanceMailConnection.status == "active")
        )
        user_ids = list(result.scalars().all())

    summary = {"users": 0, "messages": 0, "posted": 0, "staged": 0, "failed": 0}
    for user_id in user_ids:
        async with async_session() as db:
            try:
                report = await sync_user(db, user_id)
            except Exception:  # noqa: BLE001
                logger.exception("finance capture pass failed user=%s", user_id)
                summary["failed"] += 1
                continue
        summary["users"] += 1
        summary["messages"] += report.messages
        summary["posted"] += report.posted
        summary["staged"] += report.staged
        if report.status == "failed":
            summary["failed"] += 1
    return summary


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
    parser output are identical to the Gmail path, so re-parsing after a parser
    upgrade sees the same rows.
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
            outcome = await pipeline.ingest_device_capture(db, user_id, capture)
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
