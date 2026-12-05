"""One-time repair for debit-card alerts booked on a fake credit card (#566).

Before #566 verification booked every ``card_alert`` on a credit card, so a debit
card's alerts ("HDFC Bank Debit Card ending 2314 for ATM withdrawal") made a credit
card ••2314 that is really the debit card on a savings account. Two alerts that
stated different balances afterwards also merged into one row. Three repairs, run
once per owner at the end of the email pass (``processor.run_after_sync``) behind a
``finance_import_cursors`` marker (source :data:`SOURCE`):

1. **The fake card.** A live credit card whose every captured alert says "Debit
   Card" (today's ``verify.assess`` over the stored reading and body) moves its
   captured, un-edited rows and candidates to the owner's one confirmed bank account
   at that bank (``accounts.sole_account``, the resolution a new alert gets), then
   is archived. With none or several such accounts the card is left alone and logged.
2. **A lost transaction.** A capture candidate ``merged`` into a row whose own alert
   states a different balance is re-booked as its own row, made from the candidate's
   fields the way ``pipeline.book_parsed`` makes one.
3. **Cash that waits.** A waiting bank row whose only open doubt is its type and whose
   alert says cash left at an ATM posts as an expense.

Each row runs in its own savepoint; an amount is never changed; a failure is logged
and skipped; running again changes nothing more.
"""

from __future__ import annotations

import json
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import service as finance_service
from app.domains.finance.capture import accounts, hygiene, own_money, pipeline, verify
from app.domains.finance.capture.candidate import ParsedCandidate
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceBill, FinanceTransaction

logger = logging.getLogger(__name__)

SOURCE = "debit-card-repair"
VERSION = "debit-card-repair-v1"
# A pass with an item not done runs again next time, at most this many runs in all.
MAX_RUNS = 5

_TYPE_REASONS = frozenset(pipeline.TYPE_REASONS)


def _stored(record: FinanceSourceRecord | None) -> tuple[EmailExtraction, verify.Assessment] | None:
    """Today's verification of a stored alert (no model call), or ``None``."""
    if record is None or not record.extraction_encrypted:
        return None
    body = own_money._body(record)  # noqa: SLF001 - the one decrypt of the evidence body
    if not body:
        return None
    try:
        data = json.loads(decrypt_body(record.extraction_encrypted))
        extraction = EmailExtraction.model_validate(data["extraction"])
    except Exception:  # noqa: BLE001 - unreadable evidence decides nothing
        return None
    return extraction, verify.assess(
        extraction,
        body=body,
        dkim_domain=record.dkim_domain,
        received_at=record.received_at,
        subject=record.subject,
    )


async def _record_of(
    db: AsyncSession, user_id: str, source: str, external_id: str | None
) -> FinanceSourceRecord | None:
    if not external_id:
        return None
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == source,
            FinanceSourceRecord.external_message_id == external_id,
        )
    )
    return result.scalar_one_or_none()


def _debit_card_institution(record: FinanceSourceRecord | None) -> str | None:
    """The institution when today's verdict puts this alert on a bank account because
    its own wording says debit card, else ``None``."""
    reading = _stored(record)
    if reading is None or not verify.debit_card_last4(own_money._body(record)):  # noqa: SLF001
        return None
    assessment = reading[1]
    if assessment.account_kind != "bank" or not assessment.institution:
        return None
    return assessment.institution


# --- 1. The fake credit card ----------------------------------------------------


FIXED, SKIPPED, PENDING = "fixed", "skipped", "pending"


async def _repair_card(db: AsyncSession, user_id: str, card: FinanceAccount) -> str:
    """``FIXED``; ``SKIPPED`` (not a debit card's, or never ours to move); or ``PENDING``
    (it is a debit card's but its bank account is ambiguous or only discovered: later)."""
    rows = list(
        (
            await db.execute(
                select(FinanceTransaction)
                .where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.account_id == card.id,
                    FinanceTransaction.deleted_at.is_(None),
                )
                .order_by(FinanceTransaction.created_at)
            )
        ).scalars()
    )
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
    if not rows and not candidates:
        return SKIPPED
    institutions: set[str] = set()
    for candidate in candidates:
        record = await db.get(FinanceSourceRecord, candidate.source_record_id)
        institution = _debit_card_institution(record)
        if institution is None:
            return SKIPPED  # one alert that is not a debit card's: it is a real card
        institutions.add(institution)
    for row in rows:
        record = await _record_of(db, user_id, row.source, row.external_ref)
        institution = _debit_card_institution(record) if row.source == "gmail" else None
        if institution is None:
            return SKIPPED  # a row the owner made, or from another kind of evidence
        institutions.add(institution)
    if len(institutions) != 1:
        return SKIPPED
    if await _otherwise_used(db, user_id, card):
        return SKIPPED
    institution = institutions.pop()
    bank = await accounts.sole_account(db, user_id, institution=institution, kind="bank")
    if bank is None:
        logger.info(
            "debit-card repair: no single bank account for %s ••%s user=%s; left alone",
            institution,
            card.last4,
            user_id,
        )
        return PENDING
    # A candidate moves only together with its row: an owner-edited row stays on the card
    # with its candidates, and the card stays (it is not done, so the marker retries).
    kept = {row.id for row in rows if row.user_edited}
    by_row: dict[str, list[FinanceCaptureCandidate]] = {}
    loose: list[FinanceCaptureCandidate] = []
    for candidate in candidates:
        if candidate.transaction_id in kept:
            continue
        if candidate.transaction_id in {row.id for row in rows}:
            by_row.setdefault(candidate.transaction_id, []).append(candidate)
        else:
            loose.append(candidate)
    for candidate in loose:
        _point_at(candidate, bank)
    for row in rows:
        if row.id not in kept:
            await _move_row(db, user_id, row, by_row.get(row.id, []), bank)
    await db.flush()
    write_effect(EffectResource.finance)
    if kept:
        return PENDING
    await finance_service.update_account(db, user_id, card, {"is_archived": True}, owner_edit=False)
    return FIXED


def _point_at(candidate: FinanceCaptureCandidate, bank: FinanceAccount) -> None:
    candidate.account_id = bank.id
    candidate.account_last4 = bank.last4


async def _move_row(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    candidates: list[FinanceCaptureCandidate],
    bank: FinanceAccount,
) -> None:
    """Move a row and its candidates to the bank account, unless the bank already holds
    the same payment (the account alert of one withdrawal): a strong match merges (the
    row is soft-deleted, its candidate MERGED into the existing row), a medium match
    moves it and asks "possible duplicate". The mail evidence still wins."""
    for candidate in candidates:
        _point_at(candidate, bank)
    primary = next((c for c in candidates if c.status != pipeline.MERGED), None)
    match = pipeline.MatchResult(kind="none")
    if primary is not None and primary.amount_minor is not None:
        match = await pipeline._find_match(  # noqa: SLF001
            db,
            user_id,
            primary,
            exclude_candidate_id=primary.id,
            exclude_transaction_id=row.id,
            direction=row.direction,
        )
    if match.kind == "strong" and match.transaction_id:
        for candidate in candidates:
            candidate.transaction_id = match.transaction_id
            candidate.status = pipeline.MERGED
            candidate.note = "Merged on repair: the bank account already holds this payment."
            candidate.reviewed_at = pipeline.utcnow()
        row.deleted_at = pipeline.utcnow()
        return
    row.account_id = bank.id
    if match.kind == "medium" and primary is not None:
        record = await db.get(FinanceSourceRecord, primary.source_record_id)
        parsed = _parsed_of(primary, record)
        question, options = pipeline.review_prompt(
            pipeline.REASON_DUPLICATE,
            amount_minor=primary.amount_minor,
            payee=primary.merchant,
            direction=row.direction,
            day=primary.occurred_on,
        )
        question = await pipeline.duplicate_question(
            db,
            user_id,
            question,
            this=pipeline.facts_of_candidate(primary, parsed, primary.merchant),
            earlier=match.transaction_id,
        )
        primary.status = pipeline.STAGED
        primary.review_reasons = [pipeline.REASON_DUPLICATE]
        row.status = "needs_review"
        row.review_question = question[: pipeline.QUESTION_LIMIT]
        row.review_options = options


async def _otherwise_used(db: AsyncSession, user_id: str, card: FinanceAccount) -> bool:
    """A transfer leg or a bill names the card: it is more than alert rows."""
    leg = await db.execute(
        select(FinanceTransaction.id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.counter_account_id == card.id,
            FinanceTransaction.deleted_at.is_(None),
        )
        .limit(1)
    )
    if leg.first() is not None:
        return True
    bill = await db.execute(
        select(FinanceBill.id)
        .where(FinanceBill.user_id == user_id, FinanceBill.account_id == card.id)
        .limit(1)
    )
    return bill.first() is not None


async def _fix_fake_cards(db: AsyncSession, user_id: str) -> tuple[int, int]:
    """``(cards fixed, cards not done)``: a card that could not be moved yet or failed."""
    cards = list(
        (
            await db.execute(
                select(FinanceAccount)
                .where(
                    FinanceAccount.user_id == user_id,
                    FinanceAccount.kind == "credit_card",
                    FinanceAccount.is_archived.is_(False),
                )
                .order_by(FinanceAccount.created_at)
            )
        ).scalars()
    )
    fixed = open_ = 0
    for card in cards:
        try:
            async with db.begin_nested():
                outcome = await _repair_card(db, user_id, card)
            fixed += outcome == FIXED
            open_ += outcome == PENDING
        except Exception:  # noqa: BLE001 - log and skip; the next owner still runs
            logger.exception("debit-card repair: card ••%s failed user=%s", card.last4, user_id)
            open_ += 1
    return fixed, open_


# --- 2. A withdrawal merged into another one ------------------------------------


def _parsed_of(
    candidate: FinanceCaptureCandidate, record: FinanceSourceRecord | None
) -> ParsedCandidate:
    reading = _stored(record)
    extraction = reading[0] if reading is not None else None
    return ParsedCandidate(
        parser_id="gmail-llm",
        parser_version=candidate.parser_version or VERSION,
        kind=candidate.direction or "expense",
        amount_minor=candidate.amount_minor,
        merchant=extraction.merchant if extraction else candidate.merchant,
        occurred_on=candidate.occurred_on,
        account_last4=candidate.account_last4,
        account_kind=None,
        reference_id=candidate.reference_id,
        trusted=candidate.trusted,
        title=extraction.title if extraction else None,
        tags=tuple(extraction.tags) if extraction else (),
        counterparty=extraction.counterparty if extraction else None,
        place=extraction.place if extraction else None,
    )


async def _rebook(db: AsyncSession, user_id: str, candidate: FinanceCaptureCandidate) -> bool:
    record = await db.get(FinanceSourceRecord, candidate.source_record_id)
    row = (
        await finance_service.get_transaction(db, user_id, candidate.transaction_id)
        if candidate.transaction_id
        else None
    )
    if record is None or row is None or candidate.amount_minor is None:
        return False
    if candidate.account_id is None or candidate.occurred_on is None:
        return False
    account = await finance_service.get_account(db, user_id, candidate.account_id)
    if account is None or account.kind != "bank":
        return False
    # The mail evidence decides, never who merged it: an automatic merge and one the
    # owner accepted are treated alike (#566).
    theirs = await _record_of(db, user_id, row.source, row.external_ref)
    if not pipeline.evidence_proves_separate(record, theirs):
        return False
    if candidate.amount_minor != row.amount_minor:
        return False
    other_refs = await db.execute(
        select(FinanceCaptureCandidate.reference_id).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == row.id,
            FinanceCaptureCandidate.id != candidate.id,
        )
    )
    if candidate.reference_id and candidate.reference_id in {ref for (ref,) in other_refs.all()}:
        return False  # the same payment reference is the same payment
    parsed = _parsed_of(candidate, record)
    # The original's open questions stay open (the type question, say); only the "is it a
    # repeat" one is answered by the evidence. A re-booked row posts only when none is left.
    source_candidate = await finance_service._staged_candidate_of(  # noqa: SLF001
        db, user_id, row.id
    )
    reasons = [
        reason
        for reason in (
            (source_candidate.review_reasons if source_candidate is not None else None)
            or candidate.review_reasons
            or []
        )
        if reason != pipeline.REASON_DUPLICATE
    ]
    direction = candidate.direction or "expense"
    question = options = None
    if reasons:
        question, options = pipeline.review_prompt(
            reasons[0],
            amount_minor=candidate.amount_minor,
            payee=parsed.merchant or parsed.counterparty,
            direction=direction,
            day=candidate.occurred_on,
        )
    transaction = await pipeline._create_from_candidate(  # noqa: SLF001 - as book_parsed does
        db,
        user_id,
        candidate,
        record,
        head_id=candidate.suggested_head_id,
        direction=direction,
        status="needs_review" if reasons else "posted",
        parsed=parsed,
        review_question=question,
        review_options=options,
    )
    candidate.status = pipeline.STAGED if reasons else pipeline.AUTO_POSTED
    candidate.review_reasons = reasons
    candidate.transaction_id = transaction.id
    candidate.note = "Re-booked: the mail proves it is another transaction (a different balance)."
    candidate.reviewed_at = pipeline.utcnow()
    await db.flush()
    write_effect(EffectResource.finance)
    return True


async def _fix_lost_withdrawals(db: AsyncSession, user_id: str) -> tuple[int, int]:
    merged = list(
        (
            await db.execute(
                select(FinanceCaptureCandidate)
                .where(
                    FinanceCaptureCandidate.user_id == user_id,
                    FinanceCaptureCandidate.status == pipeline.MERGED,
                    FinanceCaptureCandidate.transaction_id.is_not(None),
                )
                .order_by(FinanceCaptureCandidate.created_at, FinanceCaptureCandidate.id)
            )
        ).scalars()
    )
    fixed = failed = 0
    for candidate in merged:
        try:
            async with db.begin_nested():
                if await _rebook(db, user_id, candidate):
                    fixed += 1
        except Exception:  # noqa: BLE001 - log and skip
            logger.exception(
                "debit-card repair: candidate %s failed user=%s", candidate.id, user_id
            )
            failed += 1
    return fixed, failed


# --- 3. Cash that waits on its type ----------------------------------------------


async def _post_cash(db: AsyncSession, user_id: str, row: FinanceTransaction) -> bool:
    if row.user_edited or row.status != "needs_review" or row.source != "gmail":
        return False
    account = (
        await finance_service.get_account(db, user_id, row.account_id) if row.account_id else None
    )
    if account is None or account.kind != "bank" or account.discovered:
        return False
    waiting = list(
        (
            await db.execute(
                select(FinanceCaptureCandidate).where(
                    FinanceCaptureCandidate.user_id == user_id,
                    FinanceCaptureCandidate.transaction_id == row.id,
                    FinanceCaptureCandidate.status == pipeline.STAGED,
                )
            )
        ).scalars()
    )
    reasons = {reason for candidate in waiting for reason in candidate.review_reasons or []}
    if not waiting or not reasons or not reasons <= _TYPE_REASONS:
        return False  # it waits on something besides its type: leave it
    record = await _record_of(db, user_id, row.source, row.external_ref)
    reading = own_money._reading(record)  # noqa: SLF001
    if reading is None or reading.direction != "debit":
        return False
    if not hygiene.says_cash_withdrawal(
        row.counterparty,
        row.merchant,
        row.title,
        body=own_money._body(record),  # noqa: SLF001
    ):
        return False
    await finance_service.update_transaction(
        db, user_id, row, {"direction": "expense", "status": "posted"}, owner_edit=False
    )
    for candidate in waiting:  # as a normal post leaves its candidate, never still staged
        candidate.status = pipeline.AUTO_POSTED
        candidate.reviewed_at = pipeline.utcnow()
    await db.flush()
    return True


async def _post_waiting_cash(db: AsyncSession, user_id: str) -> tuple[int, int]:
    rows = list(
        (
            await db.execute(
                select(FinanceTransaction)
                .where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.status == "needs_review",
                    FinanceTransaction.source == "gmail",
                    FinanceTransaction.deleted_at.is_(None),
                )
                .order_by(FinanceTransaction.created_at, FinanceTransaction.id)
            )
        ).scalars()
    )
    posted = failed = 0
    for row in rows:
        try:
            async with db.begin_nested():
                if await _post_cash(db, user_id, row):
                    posted += 1
        except Exception:  # noqa: BLE001 - log and skip
            logger.exception("debit-card repair: row %s failed user=%s", row.id, user_id)
            failed += 1
    return posted, failed


# --- The pass -------------------------------------------------------------------


async def run(db: AsyncSession, user_id: str) -> tuple[int, int, int, int]:
    """The three repairs, in order: ``(cards fixed, withdrawals re-booked, cash posted,
    items not done)``. An item not done (failed, or a card whose bank account is
    ambiguous or only discovered) means the pass must run again."""
    cards, cards_open = await _fix_fake_cards(db, user_id)
    rebooked, rebook_failed = await _fix_lost_withdrawals(db, user_id)
    cash, cash_failed = await _post_waiting_cash(db, user_id)
    return cards, rebooked, cash, cards_open + rebook_failed + cash_failed


def _runs_in(watermark: str | None) -> int:
    """The run count in ``VERSION:<runs>``; any other watermark counts as no runs."""
    head, _, tail = (watermark or "").partition(":")
    return int(tail) if head == VERSION and tail.isdigit() else 0


async def run_once(db: AsyncSession, user_id: str) -> None:
    """Repair once per owner (marker: source :data:`SOURCE`, watermark :data:`VERSION`).

    The marker is set only when no item is left not done; otherwise the pass runs again
    next time, up to :data:`MAX_RUNS` runs, then it logs and stops. Never raises; a
    failure rolls back and the next pass retries.
    """
    try:
        result = await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == user_id, FinanceImportCursor.source == SOURCE
            )
        )
        marker = result.scalar_one_or_none()
        if marker is not None and marker.watermark == VERSION:
            return
        runs = _runs_in(marker.watermark if marker else None)
        cards, rebooked, cash, not_done = await run(db, user_id)
        runs += 1
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=SOURCE)
            db.add(marker)
        gave_up = not_done and runs >= MAX_RUNS
        marker.watermark = VERSION if (not not_done or gave_up) else f"{VERSION}:{runs}"
        marker.last_attempt_at = pipeline.utcnow()
        marker.last_synced_at = pipeline.utcnow() if not not_done else marker.last_synced_at
        marker.last_error = f"{not_done} item(s) not done after {runs} runs" if gave_up else None
        await db.commit()
        logger.log(
            logging.WARNING if gave_up else logging.INFO,
            "finance debit-card repair user=%s cards=%d rebooked=%d cash=%d not_done=%d run=%d",
            user_id,
            cards,
            rebooked,
            cash,
            not_done,
            runs,
        )
    except Exception:  # noqa: BLE001
        await db.rollback()
        logger.exception("finance debit-card repair failed user=%s", user_id)
