"""Email evidence → ledger rows: AI reads, code verifies (#354, ADR-0055 Addendum #5).

The processor consumes ``finance_source_records`` with ``source = gmail`` and
``parse_state = pending`` (stored by the Gmail sync, #353):

1. **Read** — the extraction-tier model reads the email into
   :class:`~app.domains.finance.capture.extraction.EmailExtraction` (no tools;
   the email is delimited, truncated, untrusted data).
2. **Verify** — :func:`~app.domains.finance.capture.verify.assess` proves the
   amount/balance/digits from the body and the sender from its DKIM domain, and
   decides book / stage / evidence / ignore / receipt.
3. **Resolve** — the account by institution + last-4 (an unknown one is created
   ``discovered``), the balance from a proven available-balance line, the payee
   rule *before* the model's suggestion, and the model's Head name mapped onto
   the owner's existing Heads (never created).
4. **Book** — through the shared core (``pipeline.book_parsed``): dedupe, then
   ``posted`` only when proven + trusted + identified + confident + not a
   possible duplicate; otherwise an inline ``needs_review`` row with a question.
5. **Persist** — ``parse_state``, ``kind``, a header ``summary``, the model and
   prompt version and the extraction JSON (Fernet-encrypted) on the record.

The pass is bounded (:data:`PASS_LIMIT` emails per owner) and never calls the
model inside a write transaction: pending rows are read and the transaction is
committed, then each email is read by the model and its result written and
committed on its own. A failure costs that one record (retried next pass,
``failed`` after :data:`MAX_ATTEMPTS`). Bodies are never logged; the audit row
and telemetry carry kinds, flags and counts only.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.domains.finance import service as finance_service
from app.domains.finance.capture import cas_import, pipeline, verify
from app.domains.finance.capture.candidate import ParsedCandidate, normalize_merchant
from app.domains.finance.capture.crypto import decrypt_body, encrypt_body
from app.domains.finance.capture.extraction import PROMPT_VERSION, EmailExtraction, extract_email
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.schemas import TransactionUpdate

logger = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"
PASS_LIMIT = 40
MAX_ATTEMPTS = 3
TELEMETRY_PURPOSE = "finance_email_extraction"
AUDIT_ACTION = "finance_email_extract"
# An investment confirmation and its bank debit are the same money when the
# amounts are equal within this many days of each other *and* the debit reads as
# investing: typed investment, or paid to the platform or a clearing house. Equal
# amounts alone never turn a restaurant bill into an investment.
INVESTMENT_PAIR_DAYS = 3
INVESTMENT_PAYEE_HINTS = (
    "iccl",
    "indian clearing",
    "nse clearing",
    "clearing corp",
    "bse ltd",
    "zerodha",
    "groww",
    "nextbillion",
    "vested",
    "indmoney",
    "cams",
    "kfin",
    "mutual fund",
    "upstox",
    "kuvera",
    "coin by",
)

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@dataclass(frozen=True)
class PendingEmail:
    record_id: str
    sender: str | None
    subject: str | None
    received_at: datetime | None
    body: str


@dataclass
class OwnerContext:
    """What the model is told about the owner, and how its names map back."""

    heads: dict[str, str] = field(default_factory=dict)  # lower name -> head id
    head_names: list[str] = field(default_factory=list)
    rules: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class EmailOutcome:
    record_id: str
    kind: str
    action: str
    # posted | staged | merged | evidence | ignored | receipt | skipped
    status: str
    reasons: tuple[str, ...] = ()
    transaction_id: str | None = None


@dataclass
class ProcessReport:
    status: str = "done"  # done | busy
    processed: int = 0
    failed: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def count(self, status: str) -> None:
        self.by_status[status] = self.by_status.get(status, 0) + 1


# --- Owner context ------------------------------------------------------------


async def owner_context(db: AsyncSession, user_id: str, *, seed: bool = True) -> OwnerContext:
    heads = await finance_service.list_heads(db, user_id, seed=seed)
    names = {head.id: head.name for head in heads}
    rules = await finance_service.list_payee_rules(db, user_id)
    return OwnerContext(
        heads={head.name.lower(): head.id for head in heads},
        head_names=[head.name for head in heads],
        rules=[
            {
                "label": rule.label,
                "head": names.get(rule.head_id) if rule.head_id else None,
                "direction": rule.direction,
                "title": rule.title,
            }
            for rule in rules
        ],
    )


# --- Resolution ---------------------------------------------------------------


def _account_name(institution: str, kind: str) -> str:
    return f"{institution} Credit Card" if kind == "credit_card" else institution


async def discover_account(
    db: AsyncSession, user_id: str, *, institution: str, last4: str, kind: str
) -> FinanceAccount | None:
    """The owner's account for institution + last-4, created ``discovered`` if new.

    An account the owner archived ("not mine / not used") is never re-created:
    the row then stages without an account instead.
    """
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.last4 == last4,
            FinanceAccount.kind == kind,
        )
        .order_by(FinanceAccount.created_at)
    )
    rows = list(result.scalars().all())
    same_bank = [
        row
        for row in rows
        if row.institution is None or row.institution.lower() == institution.lower()
    ]
    for row in same_bank:
        if not row.is_archived:
            return row
    if same_bank:
        return None
    return await finance_service.create_account(
        db,
        user_id,
        {
            "name": _account_name(institution, kind),
            "kind": kind,
            "institution": institution,
            "last4": last4,
            "discovered": True,
        },
    )


async def _update_balance(
    db: AsyncSession,
    user_id: str,
    account: FinanceAccount,
    balance_minor: int,
    stated_at: datetime | None,
) -> None:
    """A proven available balance updates a bank account unless a newer one exists."""
    if account.kind != "bank" or stated_at is None:
        return
    if account.balance_as_of is not None and account.balance_as_of >= stated_at:
        return  # the backfill reads newest first; an older line never regresses it
    await finance_service.update_account(
        db,
        user_id,
        account,
        {"balance_minor": balance_minor, "balance_as_of": stated_at},
        owner_edit=False,
    )


def _review_options(extraction: EmailExtraction, context: OwnerContext) -> tuple[dict, ...]:
    """The model's one-tap answers, reduced to what the allowlist would accept.

    An option that names a field outside the allowlist, an unknown Head or a
    reference the model cannot know (ids) is dropped whole rather than trimmed.
    """
    kept: list[dict] = []
    for option in extraction.review_options[:3]:
        patch = dict(option.patch)
        if set(patch) - finance_service.REVIEW_PATCH_FIELDS:
            continue
        if "head_id" in patch or "counter_account_id" in patch:
            continue
        if "head" in patch:
            head_id = context.heads.get(str(patch.pop("head") or "").lower())
            if head_id is None:
                continue
            patch["head_id"] = head_id
        try:
            TransactionUpdate.model_validate(patch)
        except ValueError:
            continue
        kept.append({"label": option.label, "patch": patch})
    return tuple(kept)


def _without(reasons: list[str], *drop: str) -> list[str]:
    return [reason for reason in reasons if reason not in drop]


def _reads_as_investing(payees: list[str | None], platform: str | None) -> bool:
    for payee in payees:
        lowered = normalize_merchant(payee)
        if not lowered:
            continue
        if platform and normalize_merchant(platform) in lowered:
            return True
        if any(hint in lowered for hint in INVESTMENT_PAYEE_HINTS):
            return True
    return False


async def _find_investment_debit(
    db: AsyncSession, user_id: str, amount_minor: int, day, platform: str | None
) -> FinanceTransaction | None:
    """A captured bank debit that is the money behind an investment confirmation."""
    result = await db.execute(
        select(FinanceTransaction)
        .join(FinanceAccount, FinanceAccount.id == FinanceTransaction.account_id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == GMAIL_SOURCE,
            FinanceTransaction.amount_minor == amount_minor,
            FinanceTransaction.direction.in_(("expense", "transfer", "investment")),
            FinanceTransaction.occurred_on >= day - timedelta(days=INVESTMENT_PAIR_DAYS),
            FinanceTransaction.occurred_on <= day + timedelta(days=INVESTMENT_PAIR_DAYS),
            FinanceAccount.kind == "bank",
        )
        .order_by(FinanceTransaction.occurred_on)
    )
    for row in result.scalars().all():
        if row.direction == "investment" or _reads_as_investing(
            [row.counterparty, row.merchant, row.title], platform
        ):
            return row
    return None


async def _find_unpaired_investment(
    db: AsyncSession, user_id: str, amount_minor: int, day, payees: list[str | None]
) -> FinanceTransaction | None:
    """A staged investment (from a platform confirmation) still waiting for its debit."""
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == GMAIL_SOURCE,
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.direction == "investment",
            FinanceTransaction.account_id.is_(None),
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.amount_minor == amount_minor,
            FinanceTransaction.occurred_on >= day - timedelta(days=INVESTMENT_PAIR_DAYS),
            FinanceTransaction.occurred_on <= day + timedelta(days=INVESTMENT_PAIR_DAYS),
        )
    )
    for row in result.scalars().all():
        if _reads_as_investing(payees, row.counterparty):
            return row
    return None


async def _merge_evidence(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    parsed: ParsedCandidate,
    transaction: FinanceTransaction,
    note: str,
) -> pipeline.IngestOutcome:
    """Attach this email to an existing row as evidence (a merged candidate)."""
    candidate = FinanceCaptureCandidate(
        user_id=user_id,
        source=record.source,
        source_record_id=record.id,
        status=pipeline.MERGED,
        kind=parsed.kind,
        trusted=parsed.trusted,
        amount_minor=parsed.amount_minor,
        direction=parsed.kind,
        merchant=parsed.merchant or parsed.counterparty,
        occurred_on=parsed.occurred_on or transaction.occurred_on,
        account_last4=parsed.account_last4,
        account_id=transaction.account_id,
        reference_id=parsed.reference_id,
        parser_version=parsed.parser_version,
        transaction_id=transaction.id,
        note=note,
        reviewed_at=_utcnow(),
    )
    db.add(candidate)
    write_effect(EffectResource.finance)
    await db.flush()
    return pipeline.IngestOutcome(
        source_record_id=record.id,
        status=pipeline.MERGED,
        candidate_id=candidate.id,
        transaction_id=transaction.id,
        note=note,
    )


def _automated_may_edit(row: FinanceTransaction) -> bool:
    return not row.user_edited and row.source != "manual"


async def _book(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    extraction: EmailExtraction,
    assessment: verify.Assessment,
    context: OwnerContext,
) -> tuple[pipeline.IngestOutcome, tuple[str, ...]]:
    """Resolve and book one proven money-moving email; returns the reasons kept."""
    account: FinanceAccount | None = None
    account_last4 = assessment.account_last4
    if assessment.account_last4 and assessment.account_kind and assessment.institution:
        account = await discover_account(
            db,
            user_id,
            institution=assessment.institution,
            last4=assessment.account_last4,
            kind=assessment.account_kind,
        )
        if account is None:
            account_last4 = None  # an archived ("not mine") account: ask, never book
        elif assessment.balance_minor is not None:
            await _update_balance(
                db, user_id, account, assessment.balance_minor, record.received_at
            )

    # The owner's payee rule wins over the model for Head, type, tags and title.
    rule = await finance_service.find_payee_rule(db, user_id, extraction.counterparty)
    if rule is None:
        rule = await finance_service.find_payee_rule(db, user_id, extraction.merchant)
    reasons = list(assessment.reasons)
    booking_type = assessment.booking_type
    if rule is not None:
        reasons = _without(reasons, verify.LOW_CONFIDENCE)
        if rule.direction and assessment.kind != "investment_confirmation":
            booking_type = rule.direction
            reasons = _without(reasons, verify.TYPE_UNCLEAR, verify.TYPE_CONFLICT)
            if verify.type_conflicts(extraction.direction, booking_type):
                reasons.append(verify.TYPE_CONFLICT)
    head_id = rule.head_id if rule is not None and rule.head_id else None
    if head_id is None and extraction.head:
        head_id = context.heads.get(extraction.head.lower())
    title = (rule.title if rule is not None and rule.title else None) or extraction.title
    tags = list(rule.tags) if rule is not None and rule.tags else list(extraction.tags)
    counterparty = extraction.counterparty
    if assessment.kind == "investment_confirmation" and assessment.sender_class == "investment":
        counterparty = assessment.institution or counterparty

    amount = assessment.amount_minor or 0
    day = assessment.occurred_on or (record.received_at or _utcnow()).date()

    def candidate(kind: str, stage_reason: str | None) -> ParsedCandidate:
        return ParsedCandidate(
            parser_id="gmail-llm",
            parser_version=PROMPT_VERSION,
            kind=kind,
            amount_minor=assessment.amount_minor,
            merchant=extraction.merchant,
            occurred_on=assessment.occurred_on,
            account_last4=account_last4,
            account_kind=assessment.account_kind,
            reference_id=assessment.reference_id,
            trusted=assessment.sender_trusted and assessment.amount_verified,
            title=title,
            tags=tuple(tags),
            counterparty=counterparty,
            place=extraction.place,
            head_id=head_id,
            account_id=account.id if account is not None else None,
            stage_reason=stage_reason,
            review_question=extraction.review_question if stage_reason else None,
            review_options=_review_options(extraction, context) if stage_reason else (),
        )

    if assessment.kind == "investment_confirmation":
        debit = await _find_investment_debit(db, user_id, amount, day, counterparty)
        parsed = candidate("investment", reasons[0] if reasons else None)
        if debit is not None:
            # The platform confirms what the bank debit was: it is Invested.
            if _automated_may_edit(debit):
                update: dict = {"direction": "investment"}
                if not debit.counterparty and counterparty:
                    update["counterparty"] = counterparty
                if debit.status == "needs_review":
                    # The debit's open question was its type; the platform answered it.
                    update["status"] = "posted"
                await finance_service.update_transaction(
                    db, user_id, debit, update, owner_edit=False
                )
            outcome = await _merge_evidence(
                db, user_id, record, parsed, debit, "Investment confirmation for this debit."
            )
            return outcome, tuple(reasons)
        reasons.append(verify.INVESTMENT_UNPAIRED)
        parsed = candidate("investment", reasons[0])
        return await pipeline.book_parsed(db, user_id, record, parsed), tuple(reasons)

    if (
        account is not None
        and extraction.direction == "debit"
        and booking_type in ("expense", "transfer", "investment")
    ):
        payees = [extraction.counterparty, extraction.merchant, extraction.title]
        staged = await _find_unpaired_investment(db, user_id, amount, day, payees)
        if staged is not None:
            # The bank debit behind an earlier confirmation: proven both ways.
            await finance_service.update_transaction(
                db,
                user_id,
                staged,
                {"account_id": account.id, "status": "posted", "occurred_on": day},
                owner_edit=False,
            )
            outcome = await _merge_evidence(
                db,
                user_id,
                record,
                candidate("investment", None),
                staged,
                "Bank debit for an investment confirmation.",
            )
            return outcome, tuple(reasons)

    parsed = candidate(booking_type or "unknown", reasons[0] if reasons else None)
    return await pipeline.book_parsed(db, user_id, record, parsed), tuple(reasons)


# --- One record ---------------------------------------------------------------

_NOTES = {
    verify.AMOUNT_UNVERIFIED: "Evidence only: the amount is not stated in the email.",
    verify.NO_AMOUNT: "Evidence only: no amount found.",
    verify.SENDER_UNTRUSTED: "Evidence only: the sender is not a verified bank.",
}


def _note(assessment: verify.Assessment, status: str, reasons: tuple[str, ...]) -> str:
    if assessment.action == verify.IGNORE:
        return f"Not a transaction ({assessment.kind})."
    if assessment.action == verify.RECEIPT:
        return "Receipt kept to enrich the matching payment."
    if assessment.action == verify.EVIDENCE:
        return _NOTES.get(reasons[0] if reasons else "", "Evidence only.")
    if status == "posted":
        return "Booked from a verified alert."
    if status == "merged":
        return "Matched an existing transaction."
    readable = ", ".join(reason.replace("_", " ") for reason in reasons) or "needs a look"
    return f"Needs a look: {readable}."[:255]


async def apply_extraction(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    body: str,
    extraction: EmailExtraction,
    *,
    model: str,
    context: OwnerContext,
    book: bool = True,
) -> EmailOutcome:
    """Verify, resolve, book and persist one extraction (inside the caller's txn).

    ``book=False`` refreshes the stored reading only (a reparse of a record that
    already has a candidate): a record never books twice.
    """
    assessment = verify.assess(
        extraction, body=body, dkim_domain=record.dkim_domain, received_at=record.received_at
    )
    status = {
        verify.IGNORE: "ignored",
        verify.EVIDENCE: "evidence",
        verify.RECEIPT: "receipt",
    }.get(assessment.action, "skipped")
    reasons = assessment.reasons
    transaction_id: str | None = None
    if book and assessment.action in (verify.BOOK, verify.STAGE):
        outcome, reasons = await _book(db, user_id, record, extraction, assessment, context)
        transaction_id = outcome.transaction_id
        status = {
            pipeline.AUTO_POSTED: "posted",
            pipeline.STAGED: "staged",
            pipeline.MERGED: "merged",
        }.get(outcome.status, outcome.status)

    merchant = extraction.merchant or (extraction.receipt.merchant if extraction.receipt else None)
    record.parse_state = "ignored" if assessment.action == verify.IGNORE else "extracted"
    record.kind = extraction.kind
    record.summary = verify.summary_for(assessment, merchant)
    record.parser_version = PROMPT_VERSION
    record.extraction_model = model[:120]
    record.parse_note = _note(assessment, status, reasons)
    record.parsed_at = _utcnow()
    record.extraction_encrypted = encrypt_body(
        json.dumps(
            {
                "prompt_version": PROMPT_VERSION,
                "model": model,
                "extraction": extraction.model_dump(mode="json"),
                "assessment": {**assessment.as_json(), "reasons": list(reasons)},
                "outcome": status,
            }
        )
    )
    await db.flush()
    await log_llm_call(
        db,
        user_id,
        action_type=AUDIT_ACTION,
        input_summary=f"gmail evidence {record.id}",
        output_data={
            "kind": extraction.kind,
            "action": assessment.action,
            "outcome": status,
            "reasons": list(reasons),
            "amount_verified": assessment.amount_verified,
            "sender_trusted": assessment.sender_trusted,
            "confidence": extraction.confidence,
            "prompt_version": PROMPT_VERSION,
        },
        model_used=model[:100],
    )
    return EmailOutcome(
        record_id=record.id,
        kind=extraction.kind,
        action=assessment.action,
        status=status,
        reasons=tuple(reasons),
        transaction_id=transaction_id,
    )


# --- The pass -----------------------------------------------------------------


async def _pending_records(db: AsyncSession, user_id: str, limit: int) -> list[FinanceSourceRecord]:
    result = await db.execute(
        select(FinanceSourceRecord)
        .where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == GMAIL_SOURCE,
            FinanceSourceRecord.parse_state == "pending",
        )
        # Newest first: the current month fills before the six-month backlog.
        .order_by(FinanceSourceRecord.received_at.desc(), FinanceSourceRecord.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def _note_failure(db: AsyncSession, user_id: str, record_id: str, error: Exception) -> None:
    record = await db.get(FinanceSourceRecord, record_id)
    if record is None or record.user_id != user_id or record.parse_state != "pending":
        return
    record.parse_attempts = (record.parse_attempts or 0) + 1
    if record.parse_attempts >= MAX_ATTEMPTS:
        record.parse_state = "failed"
        record.parse_note = f"Extraction failed ({type(error).__name__})."[:255]
        record.parsed_at = _utcnow()
    await db.flush()


def _model_name(llm: LLMClient) -> str:
    return str(getattr(llm, "model", None) or settings.extraction_model)


async def process_pending(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None = None,
    limit: int = PASS_LIMIT,
) -> ProcessReport:
    """One bounded extraction pass over an owner's pending Gmail evidence."""
    if user_id in _in_flight:
        return ProcessReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _process_pending(db, user_id, llm=llm, limit=limit)
    finally:
        _in_flight.discard(user_id)


async def _process_pending(
    db: AsyncSession, user_id: str, *, llm: LLMClient | None, limit: int
) -> ProcessReport:
    report = ProcessReport()
    records = await _pending_records(db, user_id, limit)
    if not records:
        await db.commit()
        return report
    items: list[PendingEmail] = []
    for record in records:
        if not record.raw_body_encrypted:
            record.parse_state = "failed"
            record.parse_note = "No stored email body."
            report.failed += 1
            continue
        try:
            body = decrypt_body(record.raw_body_encrypted)
        except Exception:  # noqa: BLE001 - a rotated secret leaves unreadable evidence
            record.parse_state = "failed"
            record.parse_note = "Stored email cannot be decrypted."
            report.failed += 1
            continue
        items.append(
            PendingEmail(
                record_id=record.id,
                sender=record.sender,
                subject=record.subject,
                received_at=record.received_at,
                body=body,
            )
        )
    context = await owner_context(db, user_id)
    # End the read transaction: the model call must not hold the SQLite writer.
    await db.commit()

    llm = llm or get_llm_client(settings.extraction_model)
    model = _model_name(llm)
    for item in items:
        try:
            with telemetry.llm_call_scope(TELEMETRY_PURPOSE, user_id=user_id, session=db):
                extraction = await extract_email(
                    llm,
                    sender=item.sender,
                    subject=item.subject,
                    received_at=item.received_at,
                    body=item.body,
                    heads=context.head_names,
                    rules=context.rules,
                )
        except Exception as exc:  # noqa: BLE001 - one bad read costs one record
            logger.warning(
                "finance email extraction failed user=%s record=%s error=%s",
                user_id,
                item.record_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, item.record_id, exc)
            await db.commit()
            report.failed += 1
            continue
        try:
            record = await db.get(FinanceSourceRecord, item.record_id)
            if record is None or record.parse_state != "pending":
                report.count("skipped")  # a concurrent pass got here first
                await db.commit()
                continue
            outcome = await apply_extraction(
                db, user_id, record, item.body, extraction, model=model, context=context
            )
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            logger.warning(
                "finance email booking failed user=%s record=%s error=%s",
                user_id,
                item.record_id,
                type(exc).__name__,
            )
            await _note_failure(db, user_id, item.record_id, exc)
            await db.commit()
            report.failed += 1
            continue
        report.processed += 1
        report.count(outcome.status)
    logger.info(
        "finance email extraction user=%s processed=%d failed=%d outcomes=%s",
        user_id,
        report.processed,
        report.failed,
        report.by_status,
    )
    return report


async def process_all_pending(*, limit: int = PASS_LIMIT) -> dict[str, int]:
    """Scheduler target: one bounded pass per owner with pending Gmail evidence.

    One session and commit per owner; a failure for one owner is logged and
    swallowed so it never stops the others.
    """
    from app.core.db import async_session

    async with async_session() as db:
        result = await db.execute(
            select(FinanceSourceRecord.user_id)
            .where(
                FinanceSourceRecord.source == GMAIL_SOURCE,
                FinanceSourceRecord.parse_state == "pending",
            )
            .distinct()
        )
        user_ids = list(result.scalars().all())

    summary = {"users": 0, "processed": 0, "failed": 0}
    for user_id in user_ids:
        try:
            async with async_session() as db:
                report = await process_pending(db, user_id, limit=limit)
        except Exception:  # noqa: BLE001
            logger.exception("finance email extraction pass failed user=%s", user_id)
            summary["failed"] += 1
            continue
        summary["users"] += 1
        summary["processed"] += report.processed
        summary["failed"] += report.failed
    return summary


async def run_after_sync(db: AsyncSession, user_id: str) -> None:
    """Extract what a Gmail sync just stored; never raises (the job is the backstop).

    Statements the pass read are then handed to the CAS holdings import (#359).
    """
    try:
        await process_pending(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance email extraction after sync failed user=%s", user_id)
    try:
        await cas_import.process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance cas import after sync failed user=%s", user_id)
