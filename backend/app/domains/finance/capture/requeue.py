"""One-time requeue of rows booked before the real-data fixes (#354, ``requeue-v1``).

The first live run left every captured row waiting: FASTag tolls had no account,
card spends waited on the model's confidence, return-trip tolls looked like
repeats, and the questions were the model's own text. This pass re-applies today's
rules to those rows **in place**, from the stored reading (no model call):

- A waiting row whose open reasons are only ``no_account`` / ``low_confidence`` /
  ``possible_duplicate`` / ``new_account`` / ``type_unclear`` / ``type_conflict``
  (:data:`REASSESSED`) is re-verified (``verify.assess`` over the stored extraction
  and body), re-resolved (``processor.resolve``: a FASTag becomes its wallet, a toll
  gets its Head, tags, title and plaza) and re-classified by the own-money rules
  exactly as a fresh booking is (a transfer leg then pairs with its other leg). The
  row's type stands unless a rule decides it, and the type doubts that type raises
  stay open (``own_money.retyped``). A row the owner's payee rule would type
  differently is left alone. It is re-matched with its new key and never merged
  here: only the **later** of two matching rows asks "a separate payment?". With
  nothing open it posts; otherwise it asks the first open question (the account,
  then a possible repeat, then the rest).
- Every other waiting row keeps its reasons and state; only its question becomes
  the short deterministic one.

Never a ``user_edited`` or manual row, never a new row, never an amount change.
Each row runs in its own savepoint: a row it leaves alone leaves nothing behind
(not even a discovered account), and one bad row is logged and skipped. It runs once
per owner at the end of an extraction pass (a ``finance_import_cursors`` marker,
source ``capture-requeue``, watermark :data:`REQUEUE_VERSION`).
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
from app.domains.finance.models import FAMILY, FinanceAccount, FinanceTransaction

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
# What today's verdict may leave open on a re-booked row.
_KEPT_OPEN = (REASSESSED - {verify.POSSIBLE_DUPLICATE}) | own_money.OWN_REASONS
_FIRST = (verify.NEW_ACCOUNT, verify.POSSIBLE_DUPLICATE)


def _decrypt_json(value: bytes | None) -> dict | None:
    if not value:
        return None
    try:
        return json.loads(decrypt_body(value))
    except Exception:  # noqa: BLE001 - unreadable evidence decides nothing
        return None


def _ordered(reasons: list[str]) -> list[str]:
    """The account question first, then a possible repeat (an answer to "which
    account" must never post past it), then the rest in their order."""
    first = [reason for reason in _FIRST if reason in reasons]
    return first + [reason for reason in reasons if reason not in _FIRST]


async def _question(
    db: AsyncSession,
    user_id: str,
    reason: str,
    row: FinanceTransaction,
    account: FinanceAccount | None,
    *,
    account_kind: str | None = None,
    issuer: str | None = None,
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
        side="credit"
        if finance_service.side_of_direction(row.direction, row.flow) == "in"
        else "debit",
        amount_minor=row.amount_minor,
        payee=row.merchant or row.counterparty,
        booking_type=row.direction,
        day=row.occurred_on,
        account=account,
        issuer=issuer,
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


async def _is_original(db: AsyncSession, user_id: str, other_id: str | None) -> bool:
    """The match stands as the original: it is not itself waiting on "a separate
    payment?". So of two rows that match each other only one is ever asked, and
    "No, same one" can never remove both."""
    other = await db.get(FinanceTransaction, other_id) if other_id else None
    if other is None or other.deleted_at is not None:
        return False
    if other.status != "needs_review":
        return True
    waiting = await finance_service._staged_candidate_of(db, user_id, other.id)
    return waiting is None or verify.POSSIBLE_DUPLICATE not in (waiting.review_reasons or [])


async def _reassess(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    candidate: FinanceCaptureCandidate,
    record: FinanceSourceRecord,
    context: processor.OwnerContext,
    owner_name: str | None,
) -> tuple[dict, str | None] | None:
    """Today's verdict for one waiting row: ``(update, side)``, or ``None`` to leave it."""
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
    rule = resolved.rule
    if rule is not None and rule.direction and rule.direction != row.direction:
        return None  # the owner's rule types it otherwise: their call, not ours
    reasons = list(resolved.reasons)
    if resolved.account is None and verify.NO_ACCOUNT not in reasons:
        reasons.append(verify.NO_ACCOUNT)  # e.g. an account the owner said is not theirs

    # The own-money rules, as a fresh booking runs them (unless a rule typed it).
    flow = None
    if not (rule is not None and rule.direction):
        flow = own_money.classify(
            side=assessment.direction,
            account=resolved.account,
            account_kind=assessment.account_kind,
            payees=[resolved.counterparty, resolved.merchant],
            body=body,
            owner_name=owner_name,
            owned=await own_money._owned_accounts(db, user_id),
        )
    direction = flow.booking_type if flow is not None else row.direction
    if flow is not None or (resolved.booking_type and resolved.booking_type != direction):
        # The type stands (a rule's, or the one an earlier pass gave the row) and
        # keeps every doubt the evidence raises about it.
        reasons = own_money.retyped(
            reasons,
            direction=assessment.direction,
            credit_proven=assessment.credit_proven,
            booking_type=direction,
            own_reason=flow.stage_reason if flow is not None else None,
        )
    if not set(reasons) <= _KEPT_OPEN:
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
        direction=direction,
        flow=row.flow,
    )
    # Never both rows of a pair: only a row whose match stands may be the repeat.
    if match.kind != "none" and await _is_original(db, user_id, match.transaction_id):
        reasons.append(verify.POSSIBLE_DUPLICATE)
    reasons = _ordered(reasons)
    candidate.review_reasons = reasons

    update: dict = {}
    if account is not None and row.account_id != account.id:
        update["account_id"] = account.id
    if direction != row.direction:
        update["direction"] = direction
    if flow is not None:
        if flow.counterparty and row.counterparty != flow.counterparty:
            update["counterparty"] = flow.counterparty
        if flow.tag and flow.tag not in (row.tags or []):
            update["tags"] = [*(row.tags or []), flow.tag]
        if (
            flow.counter_account_id
            and row.counter_account_id is None
            and (account is None or account.id != flow.counter_account_id)
        ):
            update["counter_account_id"] = flow.counter_account_id
    if "toll_key" in assessment.extras:
        wanted = {
            "title": resolved.title,
            "tags": resolved.tags,
            "merchant": resolved.merchant,
            "counterparty": resolved.counterparty,
            "place": resolved.place,
        }
        if rule is None:
            wanted["head_id"] = resolved.head_id
        update.update({key: value for key, value in wanted.items() if value is not None})
    if reasons:
        question, options = await _question(
            db,
            user_id,
            reasons[0],
            row,
            account,
            account_kind=assessment.account_kind,
            issuer=flow.issuer if flow is not None else None,
        )
        update.update({"review_question": question, "review_options": options})
    else:
        update["status"] = "posted"
        candidate.status = pipeline.AUTO_POSTED
        candidate.reviewed_at = pipeline.utcnow()
    return update, assessment.direction


async def _requestion(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    candidate: FinanceCaptureCandidate,
) -> dict | None:
    """Same reasons and state; the short deterministic question."""
    reasons = _ordered(list(candidate.review_reasons or []))
    if not reasons or reasons[0] in own_money.OWN_REASONS:
        return None  # #355 already asks those in code's own words
    account = (
        await finance_service.get_account(db, user_id, row.account_id) if row.account_id else None
    )
    question, options = await _question(db, user_id, reasons[0], row, account)
    if question is None or (
        question == row.review_question and reasons == candidate.review_reasons
    ):
        return None
    candidate.review_reasons = reasons
    return {"review_question": question, "review_options": options}


async def _requeue_row(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    context: processor.OwnerContext,
    owner_name: str | None,
) -> bool:
    """One row, inside the caller's savepoint; ``True`` when it changed."""
    if row.deleted_at is not None or row.status != "needs_review" or row.user_edited:
        return False  # paired away or answered earlier in this pass
    record = await own_money._record_of(db, user_id, row)
    if record is None:
        return False
    candidate = await _staged_candidate(db, user_id, row, record)
    if candidate is None:
        return False
    side: str | None = None
    verdict = None
    if set(candidate.review_reasons or []) <= REASSESSED:
        attempt = await db.begin_nested()
        verdict = await _reassess(db, user_id, row, candidate, record, context, owner_name)
        if verdict is None:
            # Left as it was: nothing the re-resolve did stays (no stray account).
            await attempt.rollback()
            await db.refresh(row)
            await db.refresh(candidate)
        else:
            await attempt.commit()
    if verdict is None:
        update = await _requestion(db, user_id, row, candidate)
    else:
        update, side = verdict
    if not update:
        return False
    await finance_service.update_transaction(
        db, user_id, row, update, owner_edit=False, retrip=False
    )
    if row.direction == "transfer":
        await own_money.pair(db, user_id, row, side=side)  # a leg finds its other leg
    return True


async def requeue_existing(db: AsyncSession, user_id: str) -> int:
    """Re-apply today's rules to the owner's waiting captured rows; returns rows changed."""
    context = await processor.owner_context(db, user_id, seed=False)
    owner_name = await own_money._owner_name(db, user_id)
    result = await db.execute(
        select(FinanceTransaction.id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == processor.GMAIL_SOURCE,
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.user_edited.is_(False),
            # A family row (a rule the owner set) keeps its own family question.
            FinanceTransaction.direction != FAMILY,
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    changed = 0
    for row_id in list(result.scalars().all()):
        savepoint = await db.begin_nested()
        try:
            row = await db.get(FinanceTransaction, row_id, populate_existing=True)
            done = row is not None and await _requeue_row(db, user_id, row, context, owner_name)
        except Exception:  # noqa: BLE001 - one bad row is skipped, never the pass
            await savepoint.rollback()
            logger.exception("finance capture requeue skipped a row user=%s", user_id)
            continue
        if done:
            await savepoint.commit()
            changed += 1
        else:
            await savepoint.rollback()  # nothing left behind (not even an account)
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
