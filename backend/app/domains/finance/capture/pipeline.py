"""The evidence-first capture pipeline: store → parse → classify → match → book/stage.

One raw capture becomes exactly one immutable source record. The parser produces
a typed candidate; the matcher decides whether it is a duplicate of an existing
Expense (strong/medium), and only a trusted, complete, non-duplicate parse is
auto-booked. Everything else is staged as ``needs_review`` for the Money review
strip; review decisions materialise through the canonical finance service, so
they emit the ``finance`` effect and stay ordinary ledger writes (ADR-0055).

The core serves filtered Android phone captures (bank/UPI app notifications and
opt-in bank SMS). v1 is phone-only: the parser selects the template and the
evidence header is stored on the source record.

Nothing in this module calls a model, and no raw body is ever logged or read by
a report.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import user_tz
from app.domains.finance import service as finance_service
from app.domains.finance.capture.crypto import encrypt_body
from app.domains.finance.capture.models import (
    CANDIDATE_KINDS,
    FinanceCaptureCandidate,
    FinanceSourceRecord,
)
from app.domains.finance.capture.parsers import (
    BOOKABLE_KINDS,
    DIRECTIONS,
    ParsedCandidate,
    normalize_merchant,
    parse_device_capture,
    suggest_head_name,
)
from app.domains.finance.models import FinanceAccount, FinanceHead, FinanceTransaction

logger = logging.getLogger(__name__)

PHONE_SOURCE = "phone"
SMS_SOURCE = "sms"
DEVICE_SOURCES = (PHONE_SOURCE, SMS_SOURCE)

IMPORT_REVIEW_NOTE = "Imported from your message history."

AUTO_POSTED = "auto_posted"
CHOSEN = "approved"
MERGED = "merged"
STAGED = "staged"
IGNORED = "ignored"


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class IngestOutcome:
    """What one capture became. The sync/ingest reports aggregate these."""

    source_record_id: str
    status: str  # ignored | parse_failed | staged | auto_posted | merged
    candidate_id: str | None = None
    transaction_id: str | None = None
    note: str | None = None
    duplicate: bool = False


@dataclass(frozen=True)
class RawCapture:
    """One filtered Android capture before it becomes a source record.

    ``external_message_id`` is derived on the phone from the notification/SMS
    content (stable across retries) and is the idempotency key. ``sender`` is the
    app package name for notifications and the bank sender id for SMS; the raw
    body is the notification title+text or the SMS body, truncated on device.
    """

    source: str  # phone | sms
    external_message_id: str
    sender: str
    subject: str | None
    body: str
    received_at: datetime  # naive UTC, the schema's timestamp convention


@dataclass(frozen=True)
class MatchResult:
    """A dedupe decision: a strong merge, a possible duplicate, or no match."""

    kind: str  # none | strong | medium
    transaction_id: str | None = None
    reason: str | None = None


# --- Source records -----------------------------------------------------------


async def _find_source_record(
    db: AsyncSession, user_id: str, source: str, external_message_id: str
) -> FinanceSourceRecord | None:
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == source,
            FinanceSourceRecord.external_message_id == external_message_id,
        )
    )
    return result.scalar_one_or_none()


async def _candidate_for_source(
    db: AsyncSession, user_id: str, source_record_id: str
) -> FinanceCaptureCandidate | None:
    result = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.source_record_id == source_record_id,
        )
    )
    return result.scalar_one_or_none()


async def get_candidate(
    db: AsyncSession, user_id: str, candidate_id: str
) -> FinanceCaptureCandidate | None:
    result = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.id == candidate_id,
        )
    )
    return result.scalar_one_or_none()


async def list_staged_candidates(
    db: AsyncSession, user_id: str, *, limit: int = 100
) -> list[tuple[FinanceCaptureCandidate, FinanceSourceRecord]]:
    """The review queue, newest first, with the evidence header for each row."""
    result = await db.execute(
        select(FinanceCaptureCandidate, FinanceSourceRecord)
        .join(
            FinanceSourceRecord,
            FinanceSourceRecord.id == FinanceCaptureCandidate.source_record_id,
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.status == STAGED,
        )
        .order_by(FinanceCaptureCandidate.created_at.desc(), FinanceCaptureCandidate.id)
        .limit(min(max(limit, 1), 200))
    )
    return list(result.tuples().all())


# --- Resolution helpers -------------------------------------------------------


async def _resolve_account(
    db: AsyncSession, user_id: str, parsed: ParsedCandidate
) -> FinanceAccount | None:
    if not parsed.account_last4:
        return None
    statement = select(FinanceAccount).where(
        FinanceAccount.user_id == user_id,
        FinanceAccount.last4 == parsed.account_last4,
        FinanceAccount.is_archived.is_(False),
    )
    if parsed.account_kind:
        statement = statement.where(FinanceAccount.kind == parsed.account_kind)
    result = await db.execute(statement.order_by(FinanceAccount.created_at))
    return result.scalars().first()


async def _suggested_head(
    db: AsyncSession, user_id: str, parsed: ParsedCandidate
) -> FinanceHead | None:
    name = suggest_head_name(parsed.merchant)
    if name is None:
        return None
    return await finance_service.resolve_head(db, user_id, name=name, create=False)


# --- Matching -----------------------------------------------------------------


def _merchants_match(left: str | None, right: str | None) -> bool:
    a, b = normalize_merchant(left), normalize_merchant(right)
    if not a or not b:
        return False
    return a == b or a in b or b in a


async def _find_match(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    *,
    exclude_candidate_id: str,
    direction: str | None = None,
) -> MatchResult:
    """Strong = same real payment; medium = possible duplicate (must be reviewed).

    ``direction`` lets an explicit accept override choose which side of a
    same-amount pair (e.g. an unknown candidate accepted as income) is matched.

    A reference id is the strongest evidence. Without one, the same
    account/card + amount + local day + merchant is strong; the same triple with
    a different/absent merchant is medium. The matcher never assumes that two
    identical amounts on one day are the same payment without merchant agreement.
    """
    if candidate.reference_id:
        result = await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.reference_id == candidate.reference_id,
                FinanceCaptureCandidate.transaction_id.is_not(None),
                FinanceCaptureCandidate.id != exclude_candidate_id,
            )
        )
        matched_candidate = result.scalars().first()
        if matched_candidate is not None:
            duplicate = await finance_service.get_transaction(
                db, user_id, matched_candidate.transaction_id or ""
            )
            if duplicate is not None:
                return MatchResult(
                    kind="strong",
                    transaction_id=duplicate.id,
                    reason="same payment reference",
                )

    if candidate.amount_minor is None or candidate.occurred_on is None:
        return MatchResult(kind="none")

    statement = select(FinanceTransaction).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.deleted_at.is_(None),
        FinanceTransaction.direction == (direction or candidate.direction or "expense"),
        FinanceTransaction.amount_minor == candidate.amount_minor,
        FinanceTransaction.occurred_on == candidate.occurred_on,
    )
    if candidate.account_id:
        statement = statement.where(FinanceTransaction.account_id == candidate.account_id)
    rows = list((await db.execute(statement.order_by(FinanceTransaction.created_at))).scalars())
    if not rows:
        return MatchResult(kind="none")

    for row in rows:
        if _merchants_match(row.merchant, candidate.merchant):
            return MatchResult(
                kind="strong",
                transaction_id=row.id,
                reason="same account, amount, day and merchant",
            )
    return MatchResult(
        kind="medium",
        transaction_id=rows[0].id,
        reason="same amount and day; possible duplicate",
    )


# --- Materialisation ----------------------------------------------------------


async def _create_from_candidate(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    source: FinanceSourceRecord,
    *,
    head_id: str | None,
    direction: str,
    status: str = "posted",
) -> FinanceTransaction:
    """Write the canonical Expense/transfer through the one finance service."""
    data = {
        "occurred_on": candidate.occurred_on,
        "amount_minor": candidate.amount_minor,
        "my_share_minor": candidate.amount_minor,
        "direction": direction,
        "head_id": head_id,
        "account_id": candidate.account_id,
        "merchant": candidate.merchant,
        "source": source.source,
        "status": status,
        "external_ref": source.external_message_id,
    }
    return await finance_service.create_transaction(db, user_id, data)


async def _transaction_by_external_ref(
    db: AsyncSession, user_id: str, source: str, external_ref: str
) -> FinanceTransaction | None:
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.source == source,
            FinanceTransaction.external_ref == external_ref,
        )
    )
    return result.scalar_one_or_none()


# --- The ingest core ----------------------------------------------------------


async def _ingest_parsed(
    db: AsyncSession,
    user_id: str,
    *,
    source_name: str,
    external_message_id: str,
    sender: str | None,
    subject: str | None,
    body: str,
    received_at: datetime,
    parsed: ParsedCandidate | None,
    imported_history: bool = False,
) -> IngestOutcome:
    """Store one immutable source record and book/stage its parsed candidate.

    The caller has already resolved the allowlisted parser; ``None`` means
    evidence-only (still stored for audit and later re-parsing).

    ``imported_history`` marks a one-time history import. It does **not** weaken
    the gate: an imported item auto-books exactly when a live capture would
    (allowlisted trusted parser, amount, account/card identity, non-medium
    dedupe) and only gains provenance in the note when it stages for review.
    """
    existing = await _find_source_record(db, user_id, source_name, external_message_id)
    if existing is not None:
        candidate = await _candidate_for_source(db, user_id, existing.id)
        return IngestOutcome(
            source_record_id=existing.id,
            status=candidate.status if candidate is not None else "parse_failed",
            candidate_id=candidate.id if candidate is not None else None,
            transaction_id=candidate.transaction_id if candidate is not None else None,
            note=existing.parse_note,
            duplicate=True,
        )

    source = FinanceSourceRecord(
        user_id=user_id,
        source=source_name,
        external_message_id=external_message_id,
        sender=sender or None,
        subject=subject or None,
        received_at=received_at,
        raw_body_encrypted=encrypt_body(body),
        parser_version=parsed.parser_version if parsed is not None else None,
        parse_note=parsed.note if parsed is not None else None,
        parsed_at=_utcnow() if parsed is not None else None,
    )
    db.add(source)
    await db.flush()

    if parsed is None:
        # Not an allowlisted transaction template. The evidence is kept so a
        # later parser version can re-read it; nothing enters the review queue.
        source.parse_note = "No allowlisted parser matched this message."
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id, status="parse_failed", note=source.parse_note
        )

    if parsed.kind not in BOOKABLE_KINDS and parsed.kind != "unknown":
        # OTP / promo / payment request / failed / declined: evidence only.
        source.parse_note = parsed.note or parsed.kind
        await db.flush()
        return IngestOutcome(source_record_id=source.id, status="ignored", note=source.parse_note)

    tz = await user_tz(db, user_id)
    occurred_on = parsed.occurred_on
    if occurred_on is None:
        occurred_on = received_at.replace(tzinfo=UTC).astimezone(tz).date()

    account = await _resolve_account(db, user_id, parsed)
    suggested_head = await _suggested_head(db, user_id, parsed)
    candidate = FinanceCaptureCandidate(
        user_id=user_id,
        source=source_name,
        source_record_id=source.id,
        status=STAGED,
        kind=parsed.kind if parsed.kind in CANDIDATE_KINDS else "unknown",
        trusted=parsed.trusted,
        amount_minor=parsed.amount_minor,
        direction=DIRECTIONS.get(parsed.kind),
        merchant=parsed.merchant,
        occurred_on=occurred_on,
        account_last4=parsed.account_last4,
        account_id=account.id if account is not None else None,
        reference_id=parsed.reference_id,
        parser_version=parsed.parser_version,
        suggested_head_id=suggested_head.id if suggested_head is not None else None,
        note=parsed.note,
    )
    db.add(candidate)
    await db.flush()

    if parsed.kind not in BOOKABLE_KINDS:
        candidate.note = parsed.note or "Could not classify this alert."
        write_effect(EffectResource.finance)
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id,
            status=STAGED,
            candidate_id=candidate.id,
            note=candidate.note,
        )

    match = await _find_match(db, user_id, candidate, exclude_candidate_id=candidate.id)
    if match.kind == "strong":
        candidate.status = MERGED
        candidate.transaction_id = match.transaction_id
        candidate.note = match.reason or "Matched an existing expense"
        candidate.reviewed_at = _utcnow()
        write_effect(EffectResource.finance)
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id,
            status=MERGED,
            candidate_id=candidate.id,
            transaction_id=match.transaction_id,
            note=candidate.note,
        )

    trusted_and_complete = (
        parsed.trusted and parsed.amount_minor is not None and parsed.account_last4 is not None
    )
    if not trusted_and_complete or match.kind == "medium":
        if match.kind == "medium":
            candidate.note = (
                "Possible duplicate — review before booking."
                if not candidate.note
                else f"{candidate.note} Possible duplicate."
            )
        elif candidate.note is None:
            candidate.note = (
                "Missing account/card identity or amount."
                if parsed.amount_minor is not None
                else "Missing amount."
            )
        if imported_history:
            candidate.note = (
                IMPORT_REVIEW_NOTE
                if not candidate.note
                else f"{IMPORT_REVIEW_NOTE} {candidate.note}"
            )
        write_effect(EffectResource.finance)
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id,
            status=STAGED,
            candidate_id=candidate.id,
            note=candidate.note,
        )

    try:
        transaction = await _create_from_candidate(
            db,
            user_id,
            candidate,
            source,
            head_id=candidate.suggested_head_id,
            direction=candidate.direction or "expense",
        )
    except ValueError:
        # The idempotency key fired (a concurrent/replayed pass booked it first).
        transaction = await _transaction_by_external_ref(
            db, user_id, source.source, source.external_message_id
        )
        if transaction is None:
            raise
        candidate.status = MERGED
        candidate.transaction_id = transaction.id
        candidate.reviewed_at = _utcnow()
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id,
            status=MERGED,
            candidate_id=candidate.id,
            transaction_id=transaction.id,
        )

    candidate.status = AUTO_POSTED
    candidate.transaction_id = transaction.id
    candidate.reviewed_at = _utcnow()
    await db.flush()
    return IngestOutcome(
        source_record_id=source.id,
        status=AUTO_POSTED,
        candidate_id=candidate.id,
        transaction_id=transaction.id,
    )


async def ingest_device_capture(
    db: AsyncSession,
    user_id: str,
    capture: RawCapture,
    *,
    imported_history: bool = False,
) -> IngestOutcome:
    """Store and process one filtered Android notification or bank SMS.

    The phone only uploads allowlisted packages/senders and transaction-looking
    text; the server re-parses deterministically, so a client bug or a tampered
    upload cannot invent a booking. Idempotent on ``(user, source, external id)``,
    which the phone derives from the message content so a retry cannot duplicate.

    ``imported_history`` is set only by the one-time SMS-inbox backfill. It is
    provenance, not a weaker gate: imported items auto-book on the same
    trusted-complete rule as live capture and only stage when confidence is
    lower.
    """
    if capture.source not in DEVICE_SOURCES:
        raise ValueError(f"Unknown capture source: {capture.source}")
    parsed = parse_device_capture(capture.source, capture.sender, capture.subject, capture.body)
    return await _ingest_parsed(
        db,
        user_id,
        source_name=capture.source,
        external_message_id=capture.external_message_id,
        sender=capture.sender,
        subject=capture.subject,
        body=capture.body,
        received_at=capture.received_at,
        parsed=parsed,
        imported_history=imported_history,
    )


# --- Human decisions ----------------------------------------------------------


_ACCEPT_DIRECTIONS = ("expense", "refund", "income", "transfer")


async def accept_candidate(
    db: AsyncSession,
    user_id: str,
    candidate_id: str,
    *,
    head_id: str | None = None,
    head_name: str | None = None,
    direction: str | None = None,
) -> tuple[FinanceCaptureCandidate, FinanceTransaction | None]:
    """Accept a staged candidate, optionally overriding its Head or direction.

    Re-checks the dedupe matcher first: if a strongly matching transaction exists
    now (e.g. an earlier capture auto-posted it), the candidate merges into that
    row instead of booking a duplicate. The resulting write materialises through
    the one finance service, so it is a normal audited Expense; the review accept
    itself is a REST decision, not a trust-spine UndoSpec write.
    """
    candidate = await get_candidate(db, user_id, candidate_id)
    if candidate is None:
        raise ValueError("Capture candidate not found.")
    if candidate.status == CHOSEN and candidate.transaction_id:
        transaction = await finance_service.get_transaction(db, user_id, candidate.transaction_id)
        return candidate, transaction
    if candidate.status != STAGED:
        raise ValueError(f"Candidate is already {candidate.status}.")
    if candidate.amount_minor is None:
        raise ValueError("This candidate has no amount; it cannot become an expense.")

    resolved_head_id = candidate.suggested_head_id
    if head_id is not None or head_name is not None:
        head = await finance_service.resolve_head(
            db, user_id, head_id=head_id, name=head_name, create=False
        )
        if head is None:
            raise ValueError("Head not found.")
        resolved_head_id = head.id

    if direction is not None and direction not in _ACCEPT_DIRECTIONS:
        raise ValueError(f"Unsupported direction: {direction}")

    source = await db.get(FinanceSourceRecord, candidate.source_record_id)
    if source is None or source.user_id != user_id:
        raise ValueError("Capture evidence is missing.")

    # A "possible duplicate" staged earlier may now have a strong match. Merge
    # rather than book a second expense for the same real payment.
    resolved_direction = direction or candidate.direction or "expense"
    match = await _find_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=candidate.id,
        direction=resolved_direction,
    )
    if match.kind == "strong" and match.transaction_id:
        existing = await finance_service.get_transaction(db, user_id, match.transaction_id)
        if existing is not None:
            candidate.status = MERGED
            candidate.transaction_id = existing.id
            candidate.note = "Accepted as the existing expense (strong match)."
            candidate.reviewed_at = _utcnow()
            write_effect(EffectResource.finance)
            await db.flush()
            return candidate, existing

    try:
        transaction = await _create_from_candidate(
            db,
            user_id,
            candidate,
            source,
            head_id=resolved_head_id,
            direction=resolved_direction,
        )
    except ValueError:
        transaction = await _transaction_by_external_ref(
            db, user_id, source.source, source.external_message_id
        )
        if transaction is None:
            raise
    candidate.status = CHOSEN
    candidate.transaction_id = transaction.id
    candidate.reviewed_at = _utcnow()
    write_effect(EffectResource.finance)
    await db.flush()
    return candidate, transaction


async def ignore_candidate(
    db: AsyncSession, user_id: str, candidate_id: str
) -> FinanceCaptureCandidate:
    candidate = await get_candidate(db, user_id, candidate_id)
    if candidate is None:
        raise ValueError("Capture candidate not found.")
    if candidate.status == IGNORED:
        return candidate
    if candidate.status != STAGED:
        raise ValueError(f"Candidate is already {candidate.status}.")
    candidate.status = IGNORED
    candidate.ignored_at = _utcnow()
    candidate.reviewed_at = _utcnow()
    write_effect(EffectResource.finance)
    await db.flush()
    return candidate
