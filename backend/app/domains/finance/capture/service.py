"""Capture service: the human review queue over staged candidates.

Sources (email, spec #350) feed the shared evidence-first pipeline; this module
owns the human decisions over what it staged. Nothing here exposes raw message
bodies; review rows carry the evidence header (sender, subject, received time)
only.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceSourceRecord,
)
from app.domains.finance.capture.schemas import (
    AcceptCandidateResponse,
    ReviewCandidateResponse,
)
from app.domains.finance.models import FinanceHead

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
