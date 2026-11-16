"""One-time requeue of rows booked before the real-data fixes (#354, ``requeue-v1``).

The first live run left every captured row waiting: FASTag tolls had no account,
plain card spends waited on the model's confidence, return-trip tolls looked like
repeats, and the questions were the model's own text. This pass re-applies today's
rules to those rows **in place**, from the stored reading (no model call):

- A waiting row whose open reasons are only ``no_account`` / ``low_confidence`` /
  ``possible_duplicate`` / ``new_account`` / ``type_unclear`` / ``type_conflict``
  (:data:`REASSESSED`) is re-verified (``verify.assess`` over
  the stored extraction and body) and re-resolved (``processor.resolve``: a FASTag
  becomes its wallet account, a toll gets its Head, tags, title and plaza). It is
  re-matched with its new key (a toll by its own key only) and never merged here:
  a match only keeps the "a separate payment?" question. With nothing left open
  it posts; otherwise it asks the first open question (the account first).
- Every other waiting row keeps its reasons and state; only its question becomes
  the short deterministic one (the account question first when it has one).

Never a ``user_edited`` or manual row, never a new row, never an amount change.
It runs once per owner at the end of an extraction pass (a ``finance_import_cursors``
marker, source ``capture-requeue``, watermark :data:`REQUEUE_VERSION`); a failure
rolls back and retries on the next pass.
"""

from __future__ import annotations

import json
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture import own_money, pipeline, processor, verify
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceTransaction

logger = logging.getLogger(__name__)

REQUEUE_SOURCE = "capture-requeue"
REQUEUE_VERSION = "requeue-v1"
# A row waiting only on these is re-verified and re-resolved from its reading.
REASSESSED = frozenset(
    {
        verify.NO_ACCOUNT,
        verify.LOW_CONFIDENCE,
        verify.POSSIBLE_DUPLICATE,
        verify.NEW_ACCOUNT,
        # An HDFC UPI alert whose "from account 9556" the model missed also read
        # as type-unclear; today's verdict may settle both.
        verify.TYPE_UNCLEAR,
        verify.TYPE_CONFLICT,
    }
)


def _decrypt_json(value: bytes | None) -> dict | None:
    if not value:
        return None
    try:
        return json.loads(decrypt_body(value))
    except Exception:  # noqa: BLE001 - unreadable evidence decides nothing
        return None


def _first_account(reasons: list[str]) -> list[str]:
    ordered = [reason for reason in reasons if reason != verify.NEW_ACCOUNT]
    return [verify.NEW_ACCOUNT, *ordered] if verify.NEW_ACCOUNT in reasons else ordered


async def _question(
    db: AsyncSession,
    user_id: str,
    reason: str,
    row: FinanceTransaction,
    account: FinanceAccount | None,
    *,
    account_kind: str | None = None,
) -> tuple[str | None, list[dict]]:
    if reason == verify.NO_ACCOUNT:
        return pipeline.review_prompt(
            reason,
            amount_minor=row.amount_minor,
            payee=row.merchant or row.counterparty,
            direction=row.direction,
            day=row.occurred_on,
            accounts=await pipeline.answer_accounts(db, user_id, account_kind),
        )
    return own_money.question_for(
        reason,
        side="credit" if row.direction in pipeline.INFLOW else "debit",
        amount_minor=row.amount_minor,
        payee=row.merchant or row.counterparty,
        booking_type=row.direction,
        day=row.occurred_on,
        account=account,
    )


async def _staged_candidate(
    db: AsyncSession, user_id: str, row: FinanceTransaction, record: FinanceSourceRecord
) -> FinanceCaptureCandidate | None:
    result = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == row.id,
            FinanceCaptureCandidate.source_record_id == record.id,
            FinanceCaptureCandidate.status == pipeline.STAGED,
        )
    )
    return result.scalars().first()


async def _reassess(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    candidate: FinanceCaptureCandidate,
    record: FinanceSourceRecord,
    context: processor.OwnerContext,
) -> dict | None:
    """Today's verdict for one waiting row, as the update to apply (``None``: leave it)."""
    stored = _decrypt_json(record.extraction_encrypted)
    body = own_money._body(record)
    if stored is None or not body or not stored.get("extraction"):
        return None
    try:
        extraction = EmailExtraction.model_validate(stored["extraction"])
    except ValueError:
        return None
    assessment = verify.assess(
        extraction, body=body, dkim_domain=record.dkim_domain, received_at=record.received_at
    )
    if (
        assessment.action not in (verify.BOOK, verify.STAGE)
        or assessment.kind == "investment_confirmation"
        or assessment.amount_minor != row.amount_minor
        or set(assessment.reasons) - REASSESSED - pipeline.TYPE_REASONS
    ):
        return None
    resolved = await processor.resolve(
        db, user_id, record, extraction, assessment, context, take_balance=False
    )
    reasons = list(resolved.reasons)
    if resolved.account is None and verify.NO_ACCOUNT not in reasons:
        reasons.append(verify.NO_ACCOUNT)  # e.g. an account the owner said is not theirs
    if resolved.booking_type and row.direction != resolved.booking_type:
        # An earlier pass (own money, a payee rule) decided this row's type.
        reasons = [reason for reason in reasons if reason not in pipeline.TYPE_REASONS]
    if not set(reasons) <= REASSESSED - {verify.POSSIBLE_DUPLICATE}:
        return None  # today's rules raise a doubt the row never had: leave it be

    account = resolved.account
    candidate.account_id = account.id if account is not None else None
    candidate.account_last4 = resolved.account_last4
    candidate.reference_id = resolved.reference_id
    candidate.merchant = resolved.merchant or resolved.counterparty
    await db.flush()
    match = await pipeline._find_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=candidate.id,
        exclude_transaction_id=row.id,
        direction=row.direction,
    )
    if match.kind != "none":
        reasons.append(verify.POSSIBLE_DUPLICATE)  # never merged here: the owner says
    reasons = _first_account(reasons)
    candidate.review_reasons = reasons

    update: dict = {}
    if account is not None and row.account_id != account.id:
        update["account_id"] = account.id
    if "toll_key" in assessment.extras:
        wanted = {
            "title": resolved.title,
            "tags": resolved.tags,
            "merchant": resolved.merchant,
            "counterparty": resolved.counterparty,
            "place": resolved.place,
        }
        if resolved.rule is None:
            wanted["head_id"] = resolved.head_id
        update.update({key: value for key, value in wanted.items() if value is not None})
    if reasons:
        question, options = await _question(
            db, user_id, reasons[0], row, account, account_kind=assessment.account_kind
        )
        update.update({"review_question": question, "review_options": options})
    else:
        update["status"] = "posted"
        candidate.status = pipeline.AUTO_POSTED
        candidate.reviewed_at = pipeline.utcnow()
    return update


async def _requestion(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    candidate: FinanceCaptureCandidate,
) -> dict | None:
    """Same reasons and state; the short deterministic question (account first)."""
    reasons = _first_account(list(candidate.review_reasons or []))
    if not reasons or reasons[0] in own_money.OWN_REASONS:
        return None  # #355 already asks those in code's own words
    account = (
        await finance_service.get_account(db, user_id, row.account_id) if row.account_id else None
    )
    question, options = await _question(db, user_id, reasons[0], row, account)
    if question is None:
        return None
    candidate.review_reasons = reasons
    if question == row.review_question:
        return None
    return {"review_question": question, "review_options": options}


async def requeue_existing(db: AsyncSession, user_id: str) -> int:
    """Re-apply today's rules to the owner's waiting captured rows; returns rows changed."""
    context = await processor.owner_context(db, user_id, seed=False)
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == processor.GMAIL_SOURCE,
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.user_edited.is_(False),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    changed = 0
    for row in list(result.scalars().all()):
        record = await own_money._record_of(db, user_id, row)
        if record is None:
            continue
        candidate = await _staged_candidate(db, user_id, row, record)
        if candidate is None:
            continue
        reasons = set(candidate.review_reasons or [])
        update = (
            await _reassess(db, user_id, row, candidate, record, context)
            if reasons <= REASSESSED
            else None
        )
        if update is None:
            update = await _requestion(db, user_id, row, candidate)
        if update:
            await finance_service.update_transaction(
                db, user_id, row, update, owner_edit=False, retrip=False
            )
            changed += 1
    if changed:
        await finance_service.retrip_owner(db, user_id)
    await db.flush()
    return changed


async def requeue_once(db: AsyncSession, user_id: str) -> None:
    """Run :func:`requeue_existing` once per owner; never raises (the next pass retries)."""
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == REQUEUE_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == REQUEUE_VERSION:
        return
    try:
        changed = await requeue_existing(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=REQUEUE_SOURCE)
            db.add(marker)
        marker.watermark = REQUEUE_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance capture requeue user=%s changed=%d", user_id, changed)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance capture requeue failed user=%s", user_id)
