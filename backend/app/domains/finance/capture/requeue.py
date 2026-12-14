"""One-time requeue of rows booked before the real-data fixes (#354, ``requeue-v1``).

The first live run left every captured row waiting: FASTag tolls had no account,
card spends waited on the model's confidence, return-trip tolls looked like
repeats, and the questions were the model's own text. This pass re-applies today's
rules to those rows **in place**, from the stored reading (no model call):

- A waiting row whose open reasons are only ``no_account`` / ``low_confidence`` /
  ``possible_duplicate`` / ``new_account`` / ``type_unclear`` / ``type_conflict`` /
  ``card_unknown`` (:data:`REASSESSED`) is re-verified (``verify.assess`` over the
  stored extraction and body), re-resolved (``processor.resolve``: a FASTag becomes
  its wallet, a toll gets its Head, tags, title and plaza) and re-classified by the
  own-money rules exactly as a fresh booking is (a transfer leg then pairs with its other leg). The
  row's type stands unless a rule decides it, and the type doubts that type raises
  stay open (``own_money.retyped``). A row the owner's payee rule would type
  differently is left alone. It is re-matched with its new key and never merged
  here: only the **later** of two matching rows asks "a separate payment?". With
  nothing open it posts; otherwise it asks the first open question (the account,
  then a possible repeat, then the rest).
- Every other waiting row keeps its reasons and state; only its question becomes
  the short deterministic one.

``requeue-v2`` (:func:`requeue_v2`) runs the same pass again, after first
confirming every discovered account a stored alert proves is the owner's
(:func:`confirm_proven_accounts`, the "Yes, mine" path: rows that waited only on
it post), and then re-reads every captured toll, posted or waiting
(:func:`fix_tolls`: the tag's wallet, Head Travel, tags ``car``/``toll``, "Toll at
<plaza>"; never a posted row's amount or status), and drops the retired "Not mine"
answer from stored options (:func:`drop_not_mine`). An owner already on
``requeue-v1`` gets only v2; a new owner gets both in one run. ``requeue-v3`` runs
the v2 pass once more, for the ICICI tolls whose footer ("If you wish to recharge
your FASTag") had ruled them out, so each was left asking which account paid.
``requeue-v4`` runs it once more after the review-queue audit (most waiting rows
were questions code could answer): a type that code now decides where the model
doubted (the payee's posted history, a debit to a shop QR handle) is the row's
type; a ``card_unknown`` row is re-assessed too, so a card bill the owner already
answered for the same payee (or whose card now exists) posts, while one whose rule
no longer fires is left alone; a "loan"/"transfer"-tagged row keeps hygiene's
"spending or money moved?" doubt (a "credit-card" tag alone no longer raises it).
``requeue-v5`` runs it once more now that every proven debit is spending unless the
owner says otherwise (people and personal VPAs included): a debit waiting only on
"spending, family or money moved?" re-resolves through ``processor.resolve`` and posts
as an expense, unless a payee rule, history or an own-money rule decides otherwise.
``requeue-v6`` runs it once more so an Amazon Pay payment waiting on "a separate
payment?" against a same-amount charge at another named payee posts.
``requeue-v7`` first moves the rows of a "credit card" that is really the owner's
debit card onto its bank account (:func:`move_debit_card_rows`), then books again
each alert merged as "same account, amount, day and merchant" into a row whose alert
states a different time of day (:func:`split_told_apart`: two ATM withdrawals a
minute apart are two payments), and then runs the v2 pass.

Never a ``user_edited`` or manual row, never an amount change, and never a new row
except the second payment :func:`split_told_apart` proves.
Each row runs in its own savepoint: a row it leaves alone leaves nothing behind
(not even a discovered account), and one bad row is logged and skipped. It runs once
per owner at the end of an extraction pass (a ``finance_import_cursors`` marker,
source ``capture-requeue``, watermark :data:`REQUEUE_VERSION`).
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import service as finance_service
from app.domains.finance.capture import accounts, hygiene, own_money, pipeline, processor, verify
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceCardStatement,
    FinanceImportCursor,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.models import FAMILY, FinanceAccount, FinanceBill, FinanceTransaction

logger = logging.getLogger(__name__)

REQUEUE_SOURCE = "capture-requeue"
# v3: tolls whose alert footer says "recharge". v4: the review-queue audit fixes
# re-applied to rows already waiting: the "credit-card" tag is no longer own money,
# the owner's surname, payee history, shop-QR debits are spending, differing
# references are not repeats, and a card bill the owner already answered for the
# same payee (``card_unknown`` is now re-assessed). v5: a proven debit whose only
# doubt is its type is spending, people included (``processor.resolve``). v6: an
# Amazon Pay payment and a same-amount charge that each name a different payee are
# two payments, not a possible repeat (``amazon_pay.tells_apart``).
# v7: debit-card rows off a credit card onto the bank account; merged alerts that
# state a different time from their row book on their own.
REQUEUE_VERSION = "requeue-v7"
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
        # "Paying your card?": settled when the owner answered it for the same payee
        # or the card now exists (v4); otherwise the same question stays.
        own_money.CARD_UNKNOWN,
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


def _stored_reading(
    record: FinanceSourceRecord | None,
) -> tuple[EmailExtraction, verify.Assessment] | None:
    """Today's verification of a stored email, from its stored reading (no model)."""
    if record is None:
        return None
    stored = _decrypt_json(record.extraction_encrypted)
    body = own_money._body(record)
    if stored is None or not body or not stored.get("extraction"):
        return None
    try:
        extraction = EmailExtraction.model_validate(stored["extraction"])
    except ValueError:
        return None
    assessment = verify.assess(
        extraction,
        body=body,
        dkim_domain=record.dkim_domain,
        received_at=record.received_at,
        subject=record.subject,
    )
    return extraction, assessment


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
    institution: str | None = None,
    tail: str | None = None,
    issuer: str | None = None,
    earlier: str | None = None,
) -> tuple[str | None, list[dict]]:
    if reason == verify.POSSIBLE_DUPLICATE:
        question, options = pipeline.review_prompt(
            reason,
            amount_minor=row.amount_minor,
            payee=row.merchant or row.counterparty,
            direction=row.direction,
            day=row.occurred_on,
        )
        this = await pipeline.facts_of_transaction(db, user_id, row)
        if account is not None:
            this = replace(this, account_id=account.id)
        if earlier is None:
            found = await pipeline.earlier_of(db, user_id, row)
            earlier = found.id if found is not None else None
        return await pipeline.duplicate_question(
            db, user_id, question, this=this, earlier=earlier
        ), options
    if reason == verify.NO_ACCOUNT:
        return pipeline.review_prompt(
            reason,
            amount_minor=row.amount_minor,
            payee=row.merchant or row.counterparty,
            direction=row.direction,
            day=row.occurred_on,
            accounts=await pipeline.answer_accounts(db, user_id, account_kind, institution, tail),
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
    reading = _stored_reading(record)
    if reading is None:
        return None
    extraction, assessment = reading
    body = own_money._body(record)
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
            owned=(owned := await own_money._owned_accounts(db, user_id)),
            lender_names=await own_money._lender_names(db, user_id, owned),
            amount_minor=row.amount_minor,
        )
        flow = await own_money._without_repeat_card_question(
            db, user_id, flow, [resolved.counterparty, resolved.merchant]
        )
    if flow is None and set(candidate.review_reasons or []) & own_money.OWN_REASONS:
        return None  # it waits on an own-money rule that no longer fires: leave it be
    if flow is not None:
        direction = flow.booking_type
    elif not (rule is not None and rule.direction) and resolved.booking_type not in (
        None,
        assessment.booking_type,
    ):
        # Code typed it where the model doubted (the payee's history, a plain debit).
        direction = resolved.booking_type
    else:
        direction = row.direction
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
    if (
        flow is None
        and direction == "expense"
        and verify.TYPE_UNCLEAR in (candidate.review_reasons or [])
        and verify.TYPE_UNCLEAR not in reasons
        and hygiene.has_own_money_tag(row.tags)
    ):
        reasons.append(verify.TYPE_UNCLEAR)  # hygiene's "loan"/"transfer" doubt stands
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
        if direction == "expense" and row.head_id is None and resolved.head_id:
            update["head_id"] = resolved.head_id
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
            institution=assessment.institution,
            tail=assessment.account_tail,
            issuer=flow.issuer if flow is not None else None,
            earlier=match.transaction_id,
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


def _candidate_state(candidate: FinanceCaptureCandidate) -> tuple:
    return (
        candidate.status,
        tuple(candidate.review_reasons or ()),
        candidate.account_id,
        candidate.account_last4,
        candidate.reference_id,
        candidate.merchant,
    )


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
    before = _candidate_state(candidate)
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
    # Only what differs: a re-run that reaches the same verdict changes nothing.
    update = {key: value for key, value in (update or {}).items() if getattr(row, key) != value}
    if not update and _candidate_state(candidate) == before:
        return False
    if update:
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


# --- requeue-v2: accounts the evidence proves, tolls kept as Fuel -----------------


def _names_account(account: FinanceAccount, assessment: verify.Assessment) -> bool:
    """The alert's proven identity is this account (bank, kind and digits)."""
    return (
        assessment.account_kind == account.kind
        and assessment.account_last4 == account.last4
        and accounts.same_institution(assessment.institution, account.institution)
    )


async def confirm_proven_accounts(db: AsyncSession, user_id: str) -> int:
    """Confirm each discovered account a stored alert proves is the owner's.

    The proof is today's verification of the evidence already on the account's
    rows (``Assessment.account_owned``, no model call). Confirming goes through the
    owner's "Yes, mine" path, so every row that waited only on the account posts
    and a row with another open question asks that next. One savepoint per account.
    """
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.discovered.is_(True),
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceAccount.created_at)
    )
    confirmed = 0
    for account in list(result.scalars().all()):
        rows = await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id,
                FinanceTransaction.account_id == account.id,
                FinanceTransaction.deleted_at.is_(None),
                FinanceTransaction.source == processor.GMAIL_SOURCE,
            )
        )
        proven = False
        for row in rows.scalars().all():
            reading = _stored_reading(await own_money._record_of(db, user_id, row))
            if (
                reading is not None
                and reading[1].account_owned
                and _names_account(account, reading[1])
            ):
                proven = True
                break
        if not proven:
            continue
        savepoint = await db.begin_nested()
        try:
            done = await accounts.confirm_owned(db, user_id, account)
        except Exception:  # noqa: BLE001 - one bad account is skipped, never the pass
            await savepoint.rollback()
            logger.exception("finance capture requeue skipped an account user=%s", user_id)
            continue
        await savepoint.commit()
        confirmed += int(done)
    return confirmed


async def _fix_toll(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    context: processor.OwnerContext,
) -> bool:
    """A toll a pass booked as the model read it: its wallet, Travel, tags, title.

    Never the amount, and never the status of a posted row; a waiting row whose
    only missing piece was the account then asks its next question (or posts).
    """
    record = await own_money._record_of(db, user_id, row)
    reading = _stored_reading(record)
    if reading is None:
        return False
    extraction, assessment = reading
    if (
        "toll_key" not in assessment.extras
        or assessment.action not in (verify.BOOK, verify.STAGE)
        or assessment.amount_minor != row.amount_minor
    ):
        return False
    resolved = await processor.resolve(
        db, user_id, record, extraction, assessment, context, take_balance=False
    )
    account = resolved.account
    update: dict = {}
    if account is not None and row.account_id != account.id:
        update["account_id"] = account.id
    wanted = {
        "title": resolved.title,
        "tags": resolved.tags,
        "merchant": resolved.merchant,
        "counterparty": resolved.counterparty,
        # The plaza table turns a plaza into its city on write: set it only once.
        "place": resolved.place if row.place is None else None,
    }
    if resolved.rule is None:
        wanted["head_id"] = resolved.head_id  # Travel, the owner's own Head only
    update.update(
        {key: value for key, value in wanted.items() if value and getattr(row, key) != value}
    )
    candidate = await _staged_candidate(db, user_id, row, record)
    if candidate is None:
        found = await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.transaction_id == row.id,
                FinanceCaptureCandidate.source_record_id == record.id,
            )
        )
        candidate = found.scalars().first()
    if row.status == "needs_review" and candidate is not None and account is not None:
        before = list(candidate.review_reasons or [])
        reasons = [reason for reason in before if reason != verify.NO_ACCOUNT]
        if account.discovered and verify.NEW_ACCOUNT not in reasons:
            reasons.append(verify.NEW_ACCOUNT)
        reasons = _ordered(reasons)
        if reasons != before:
            candidate.review_reasons = reasons
            if reasons:
                question, options = await _question(db, user_id, reasons[0], row, account)
                update.update({"review_question": question, "review_options": options})
            else:
                update["status"] = "posted"
                candidate.status = pipeline.AUTO_POSTED
                candidate.reviewed_at = pipeline.utcnow()
    if not update:
        return False
    if candidate is not None:
        candidate.account_id = account.id if account is not None else candidate.account_id
        candidate.account_last4 = resolved.account_last4 or candidate.account_last4
        candidate.reference_id = resolved.reference_id or candidate.reference_id
        candidate.merchant = resolved.merchant or candidate.merchant
    await finance_service.update_transaction(
        db, user_id, row, update, owner_edit=False, retrip=False
    )
    return True


async def fix_tolls(db: AsyncSession, user_id: str) -> int:
    """Re-read every captured toll (posted or waiting, never ``user_edited``)."""
    context = await processor.owner_context(db, user_id, seed=False)
    result = await db.execute(
        select(FinanceTransaction.id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == processor.GMAIL_SOURCE,
            FinanceTransaction.user_edited.is_(False),
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    changed = 0
    for row_id in list(result.scalars().all()):
        savepoint = await db.begin_nested()
        try:
            row = await db.get(FinanceTransaction, row_id, populate_existing=True)
            done = (
                row is not None
                and row.deleted_at is None
                and await _fix_toll(db, user_id, row, context)
            )
        except Exception:  # noqa: BLE001 - one bad row is skipped, never the pass
            await savepoint.rollback()
            logger.exception("finance capture toll fix skipped a row user=%s", user_id)
            continue
        if done:
            await savepoint.commit()
            changed += 1
        else:
            await savepoint.rollback()  # nothing left behind (not even an account)
    return changed


async def drop_not_mine(db: AsyncSession, user_id: str) -> int:
    """Remove the retired "Not mine" answer from stored review options."""
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.review_options.is_not(None),
        )
    )
    changed = 0
    for row in result.scalars().all():
        options = list(row.review_options or [])
        kept = [
            option
            for option in options
            if (option.get("patch") or {}).get("account_answer") != "not_mine"
        ]
        if kept != options:
            row.review_options = kept
            changed += 1
    await db.flush()
    return changed


# --- requeue-v7: debit cards are bank accounts; told-apart alerts are two rows --------


async def _names_the_account(db: AsyncSession, user_id: str, account_id: str) -> bool:
    """Something besides captured alerts names the account: a bill, a card statement,
    a loan report, a transfer leg, or a row that is not an untouched captured one."""
    checks = (
        select(FinanceBill.id).where(
            FinanceBill.user_id == user_id, FinanceBill.account_id == account_id
        ),
        select(FinanceCardStatement.id).where(
            FinanceCardStatement.user_id == user_id, FinanceCardStatement.account_id == account_id
        ),
        select(FinanceLoanReport.id).where(
            FinanceLoanReport.user_id == user_id, FinanceLoanReport.account_id == account_id
        ),
        select(FinanceTransaction.id).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.counter_account_id == account_id,
        ),
        select(FinanceTransaction.id).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.account_id == account_id,
            (FinanceTransaction.source != processor.GMAIL_SOURCE)
            | FinanceTransaction.user_edited.is_(True)
            | FinanceTransaction.counter_account_id.is_not(None),
        ),
    )
    for statement in checks:
        found = await db.execute(statement.limit(1))
        if found.first() is not None:
            return True
    return False


async def move_debit_card_rows(db: AsyncSession, user_id: str) -> int:
    """A "credit card" every alert of which is the owner's debit card: its rows and
    their candidates move to the owner's one bank account at that bank, and it is
    archived (never re-discovered; restorable). Returns the cards moved.

    Before the fix a card alert was always a credit card, so "using your HDFC Bank
    Debit Card ending 2314" discovered "HDFC Bank Credit Card ••2314" (production).
    Left alone when any alert on it reads otherwise today, when anything else names
    it, or when the bank has no one confirmed bank account to move onto.
    """
    result = await db.execute(
        select(FinanceAccount).where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == "credit_card",
            FinanceAccount.is_archived.is_(False),
            FinanceAccount.statement_pattern_id.is_(None),
        )
    )
    moved = 0
    for card in list(result.scalars().all()):
        candidates = list(
            (
                await db.execute(
                    select(FinanceCaptureCandidate).where(
                        FinanceCaptureCandidate.user_id == user_id,
                        FinanceCaptureCandidate.account_id == card.id,
                    )
                )
            ).scalars()
        )
        if not candidates or not card.institution:
            continue
        readings = [
            _stored_reading(await db.get(FinanceSourceRecord, candidate.source_record_id))
            for candidate in candidates
        ]
        if not all(
            reading is not None
            and reading[1].kind == "card_alert"
            and reading[1].account_kind == "bank"
            for reading in readings
        ):
            continue
        if await _names_the_account(db, user_id, card.id):
            continue
        bank = await accounts.sole_account(db, user_id, institution=card.institution, kind="bank")
        if bank is None:
            continue
        rows = await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id, FinanceTransaction.account_id == card.id
            )
        )
        for row in rows.scalars().all():
            row.account_id = bank.id
        for candidate in candidates:
            candidate.account_id = bank.id
            candidate.account_last4 = bank.last4
        card.is_archived = True
        card.archived_at = pipeline.utcnow()
        moved += 1
    await db.flush()
    return moved


async def _time_of(db: AsyncSession, candidate: FinanceCaptureCandidate) -> str | None:
    """The candidate's stated time, read from its stored alert when it has none yet."""
    if candidate.stated_time is None:
        reading = _stored_reading(await db.get(FinanceSourceRecord, candidate.source_record_id))
        if reading is not None and reading[1].stated_time:
            candidate.stated_time = reading[1].stated_time
    return candidate.stated_time


async def split_told_apart(db: AsyncSession, user_id: str) -> int:
    """Book again each alert merged by amount, day and merchant into a row whose alert
    states a different time of day: it is a second payment. Returns the rows booked.

    The merged candidate is replaced by a fresh booking of its stored reading, exactly
    as today's capture books it (the matcher now tells the two apart by
    ``stated_time``). An alert or a row with no stated time stays merged.
    """
    result = await db.execute(
        select(FinanceCaptureCandidate).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.status == pipeline.MERGED,
            FinanceCaptureCandidate.note == pipeline.SAME_PAYMENT_REASON,
            FinanceCaptureCandidate.transaction_id.is_not(None),
        )
    )
    context = await processor.owner_context(db, user_id, seed=False)
    booked = 0
    for merged in list(result.scalars().all()):
        record = await db.get(FinanceSourceRecord, merged.source_record_id)
        reading = _stored_reading(record)
        if record is None or reading is None:
            continue
        extraction, assessment = reading
        if not assessment.stated_time or assessment.action not in (verify.BOOK, verify.STAGE):
            continue
        others = (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.user_id == user_id,
                    FinanceCaptureCandidate.transaction_id == merged.transaction_id,
                    FinanceCaptureCandidate.id != merged.id,
                )
            )
        ).scalars()
        theirs = [time for other in list(others) if (time := await _time_of(db, other))]
        if not theirs or any(verify.same_moment(assessment.stated_time, t) for t in theirs):
            continue
        savepoint = await db.begin_nested()
        try:
            await db.delete(merged)
            await db.flush()
            outcome, reasons = await processor._book(  # noqa: SLF001 - capture's own booking
                db, user_id, record, extraction, assessment, context
            )
            status = {
                pipeline.AUTO_POSTED: "posted",
                pipeline.STAGED: "staged",
                pipeline.MERGED: "merged",
            }.get(outcome.status, outcome.status)
            record.parse_note = processor._note(assessment, status, tuple(reasons))  # noqa: SLF001
            await db.flush()
        except Exception:  # noqa: BLE001 - one bad alert is skipped, never the pass
            await savepoint.rollback()
            logger.exception("finance capture split skipped an alert user=%s", user_id)
            continue
        await savepoint.commit()
        booked += outcome.status != pipeline.MERGED
    return booked


async def requeue_v2(db: AsyncSession, user_id: str) -> int:
    """``requeue-v2``: accounts the stored evidence proves, then the waiting rows
    re-applied (``requeue-v1``'s pass, now confirming proven accounts and reading
    subject-cued tolls), then every captured toll; returns rows/accounts changed.
    ``requeue-v7`` moves debit-card rows and splits told-apart alerts first."""
    changed = await move_debit_card_rows(db, user_id)
    changed += await split_told_apart(db, user_id)
    changed += await confirm_proven_accounts(db, user_id)
    changed += await requeue_existing(db, user_id)
    tolls = await fix_tolls(db, user_id)
    changed += tolls + await drop_not_mine(db, user_id)
    if tolls:
        await finance_service.retrip_owner(db, user_id)
    if changed:
        write_effect(EffectResource.finance)
    await db.flush()
    return changed


async def requeue_once(db: AsyncSession, user_id: str) -> None:
    """Run :func:`requeue_v2` once per owner; never raises (the next pass retries)."""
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
        changed = await requeue_v2(db, user_id)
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
