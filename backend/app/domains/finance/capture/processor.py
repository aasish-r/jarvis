"""Email evidence → ledger rows: AI reads, code verifies (#354, ADR-0055 Addendum #5).

The processor consumes ``finance_source_records`` with ``source = gmail`` and
``parse_state = pending`` (stored by the Gmail sync, #353):

1. **Claim** — each record is claimed with a conditional
   ``UPDATE … SET parse_state = 'processing' WHERE parse_state = 'pending'`` so two
   passes can never read (and book) the same email.
2. **Read** — the extraction-tier model reads the email into
   :class:`~app.domains.finance.capture.extraction.EmailExtraction` (no tools;
   the email is nonce-delimited, truncated, untrusted data).
3. **Verify** — :func:`~app.domains.finance.capture.verify.assess` proves and
   anchors the amount, proves the sender, digits and reference, and decides
   book / stage / evidence / ignore / receipt.
4. **Resolve** — the account by institution + last-4 (``accounts``), the
   payee rule *before* the model's suggestion, and the model's Head name mapped
   onto the owner's existing Heads (never created). An account the alert itself
   proves is the owner's is confirmed by code; a row on any other unconfirmed
   account waits for "Is HDFC Bank ••2210 yours?".
5. **Book** — through the shared core (``pipeline.book_parsed``), or by pairing
   an investment confirmation with its bank debit (``investments``).
6. **Persist** — ``parse_state``, ``kind``, a header ``summary``, the model and
   prompt version and the extraction JSON (Fernet-encrypted) on the record.

The pass is bounded (:data:`PASS_LIMIT` emails per owner) and never calls the
model inside a write transaction: records are claimed and the transaction is
committed, then each email is read by the model and its result written and
committed on its own. A failure costs that one record (back to ``pending`` for
the next pass, ``failed`` after :data:`MAX_ATTEMPTS`); a claim left behind by a
crashed pass is reclaimed after :data:`STALE_CLAIM`. Bodies are never logged;
the audit row and telemetry carry kinds, flags and counts only.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import telemetry
from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.models import LLMCall
from app.core.time import user_tz
from app.domains.finance import places
from app.domains.finance import service as finance_service
from app.domains.finance.capture import (
    accounts,
    amazon_pay,
    balance_notice,
    card_statements,
    cas_import,
    cashback,
    debit_card_repair,
    fastag,
    history,
    investments,
    loan_report,
    one_off,
    own_money,
    pipeline,
    receipts,
    triage,
    verify,
)
from app.domains.finance.capture.candidate import ParsedCandidate
from app.domains.finance.capture.crypto import decrypt_body, encrypt_body
from app.domains.finance.capture.extraction import PROMPT_VERSION, EmailExtraction, extract_email
from app.domains.finance.capture.models import FinanceSourceRecord
from app.domains.finance.capture.trust import institution_for_domain, sender_class
from app.domains.finance.models import FinanceAccount
from app.domains.finance.schemas import TransactionUpdate

logger = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"
# One pass drains a backlog quickly but stays bounded: at most PASS_LIMIT emails
# or PASS_SECONDS of wall time (checked between batches), with at most
# CONCURRENCY model calls in flight. Writes stay serial, one commit per email.
PASS_LIMIT = 150
PASS_SECONDS = 240.0
CONCURRENCY = 4
# Triaged emails do not spend the read cap, but one pass still settles at most
# this many records per model read allowed (a bound on the pass's DB work).
SETTLED_PER_READ = 10
MAX_ATTEMPTS = 3
STALE_CLAIM = timedelta(minutes=30)
TELEMETRY_PURPOSE = "finance_email_extraction"
AUDIT_ACTION = "finance_email_extract"

_in_flight: set[str] = set()


@dataclass(frozen=True)
class PendingEmail:
    record_id: str
    sender: str | None
    subject: str | None
    received_at: datetime | None
    body: str
    sender_class: str | None = None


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


def model_name(llm: LLMClient) -> str:
    return str(getattr(llm, "model", None) or settings.extraction_model)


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


# --- Review text --------------------------------------------------------------

_ALLOWED_FLOWS = {
    "debit": set(pipeline.OUTFLOW) | {"family"},
    "credit": set(pipeline.INFLOW) | {"transfer", "family"},
}


def review_options(
    extraction: EmailExtraction, context: OwnerContext, direction: str | None
) -> tuple[dict, ...]:
    """The model's one-tap answers, reduced to what code allows.

    An option is dropped whole when it names a field outside the allowlist, an
    unknown Head or an id the model cannot know, or when it would retype the row
    against the proven money flow (an "income" answer on a proven debit).
    """
    kept: list[dict] = []
    allowed = _ALLOWED_FLOWS.get(direction or "")
    for option in extraction.review_options[:3]:
        patch = dict(option.patch)
        if not patch or set(patch) - finance_service.REVIEW_PATCH_FIELDS:
            # An empty patch answers nothing: its label ("Not mine") would claim
            # an effect the tap does not have.
            continue
        if {
            "head_id",
            "counter_account_id",
            "account_id",
            "account_answer",
            "duplicate_answer",
        } & set(patch):
            continue
        if allowed is not None and patch.get("direction") and patch["direction"] not in allowed:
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


_HISTORY_TYPE_REASONS = frozenset({verify.LOW_CONFIDENCE, verify.TYPE_UNCLEAR})
_HISTORY_REASONS = _HISTORY_TYPE_REASONS | {verify.NO_ACCOUNT}


def _history_may_type(assessment: verify.Assessment, booking_type: str | None) -> bool:
    """History never types a row whose own evidence already says something stronger:
    no proven side, or a refund reading (cashback, reversal) stays the capture's."""
    return assessment.direction is not None and booking_type != "refund"


def _plain_debit_is_spending(assessment: verify.Assessment) -> bool:
    """A proven debit is spending unless the owner says otherwise: shop QR or person;
    its type is never asked, whatever other doubt is open. Never a credit, a toll or an
    investment confirmation."""
    return (
        assessment.direction == "debit"
        and assessment.kind != "investment_confirmation"
        and "toll_key" not in assessment.extras
    )


# --- Statements (#359 hooks in here) ------------------------------------------


async def handle_statement(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    extraction: EmailExtraction | None,  # noqa: ARG001 - None when triage settled it
) -> None:
    """A statement never books. A CAS from a trusted sender is queued for the
    holdings import (#359), which fetches and reads its PDF after this write
    transaction commits (``run_after_sync``) — never a network call here."""
    await cas_import.register(db, user_id, record)
    # A card statement from HDFC or ICICI (#528) is read for its facts the same way.
    await card_statements.register(db, user_id, record, kind="statement")
    # A loan report from a bank or a trusted lender (#541) is read the same way.
    await loan_report.register(db, user_id, record, kind="statement")


# --- Triage (no model call) ---------------------------------------------------


async def apply_triage(
    db: AsyncSession, user_id: str, record: FinanceSourceRecord, settled: triage.Triage
) -> EmailOutcome:
    """Settle an email code already understands: no model call, never a row."""
    institution = institution_for_domain(record.dkim_domain)
    label = verify.KIND_LABELS.get(settled.kind, "mail")
    record.parse_state = settled.parse_state
    record.kind = settled.kind
    record.summary = (f"{institution} {label}" if institution else label.capitalize())[:255]
    record.parse_note = f"Not read: {settled.reason.replace('_', ' ')}."
    record.parser_version = triage.TRIAGE_VERSION
    record.extraction_model = None
    record.parsed_at = pipeline.utcnow()
    if settled.kind == "statement":
        await handle_statement(db, user_id, record, None)
    if settled.balance is not None:
        # A bank's balance notice books nothing but moves the account's balance.
        record.summary = balance_notice.summary(institution, settled.balance)
        await balance_notice.apply(db, user_id, record, settled.balance)
    await db.flush()
    return EmailOutcome(
        record_id=record.id,
        kind=settled.kind,
        action=verify.IGNORE,
        status="triaged",
        reasons=(settled.reason,),
    )


def triage_record(record: FinanceSourceRecord, body: str) -> triage.Triage | None:
    return triage.triage(
        sender=record.sender,
        subject=record.subject,
        dkim_domain=record.dkim_domain,
        body=body,
        has_pdf=bool(record.attachments_json),
        pdf_names=tuple(str(a.get("filename") or "") for a in cas_import.pdf_attachments(record)),
    )


async def extraction_progress(db: AsyncSession, user_id: str) -> dict[str, int]:
    """``{pending, processed}`` over the owner's Gmail evidence ("Reading N of M")."""
    result = await db.execute(
        select(FinanceSourceRecord.parse_state, func.count())
        .where(FinanceSourceRecord.user_id == user_id, FinanceSourceRecord.source == GMAIL_SOURCE)
        .group_by(FinanceSourceRecord.parse_state)
    )
    counts = dict(result.tuples().all())
    pending = counts.get("pending", 0) + counts.get("processing", 0)
    processed = sum(counts.values()) - pending
    return {"pending": int(pending), "processed": int(processed)}


# --- Booking ------------------------------------------------------------------


_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)")


async def _stated_at(
    db: AsyncSession, user_id: str, assessment: verify.Assessment, extraction: EmailExtraction
) -> datetime | None:
    """When the email says the money moved (owner-local → naive UTC), or ``None``."""
    if assessment.occurred_on is None:
        return None
    match = _TIME_RE.search(extraction.occurred_at_text or "")
    hour, minute, second = (
        (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)) if match else (0, 0, 0)
    )
    tz = await user_tz(db, user_id)
    local = datetime.combine(assessment.occurred_on, dt_time(hour, minute, second), tzinfo=tz)
    return local.astimezone(UTC).replace(tzinfo=None)


async def _local_day(db: AsyncSession, user_id: str, record: FinanceSourceRecord):
    stamp = record.received_at or pipeline.utcnow()
    tz = await user_tz(db, user_id)
    return stamp.replace(tzinfo=UTC).astimezone(tz).date()


@dataclass
class Resolution:
    """One proven email resolved against the owner: account, rule, suggestion."""

    account: FinanceAccount | None
    account_last4: str | None
    rule: object | None
    reasons: list[str]
    booking_type: str | None
    head_id: str | None
    title: str | None
    tags: list[str]
    counterparty: str | None
    merchant: str | None
    place: str | None
    reference_id: str | None
    day: date


async def resolve(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    extraction: EmailExtraction,
    assessment: verify.Assessment,
    context: OwnerContext,
    *,
    take_balance: bool = True,
) -> Resolution:
    """The account (discovered if new), the payee rule, the open reasons and the
    suggestion for one proven email. Shared by booking and the requeue."""
    account: FinanceAccount | None = None
    account_last4 = assessment.account_last4
    identified = bool(account_last4) or assessment.account_kind == "wallet"
    if identified and assessment.account_kind and assessment.institution:
        account = await accounts.discover_account(
            db,
            user_id,
            institution=assessment.institution,
            last4=account_last4,
            kind=assessment.account_kind,
            vehicle=assessment.extras.get("toll_vehicle"),
        )
        if account is not None and account.discovered and assessment.account_owned:
            # The bank's own alert says it is the owner's: no question to ask.
            await accounts.confirm_owned(db, user_id, account)
        if account is None:
            account_last4 = None  # an archived account: ask, never book
    named = account is not None

    if (
        account is None
        and not identified
        and assessment.sender_account_ok
        and assessment.account_kind in ("bank", "credit_card")
        and assessment.institution
    ):
        # The body gave no digits, but the sender is the bank: the owner's one
        # account of that kind there is the one. Zero or several: the question stays.
        account = await accounts.sole_account(
            db,
            user_id,
            institution=assessment.institution,
            kind=assessment.account_kind,
            tail=assessment.account_tail,
        )
        if account is not None:
            account_last4 = account.last4
            # "Account XX947" names the account; a body with no digits does not,
            # so its balance could be another account's (or a FASTag's).
            named = assessment.account_tail is not None

    if (
        account is not None
        and named
        and take_balance
        and assessment.balance_minor is not None
        and not account.discovered
    ):
        # Only a confirmed account the body names takes a balance, and only as of
        # the time the email itself states (never the received time).
        stated_at = await _stated_at(db, user_id, assessment, extraction)
        if stated_at is not None:
            await accounts.update_balance(db, user_id, account, assessment.balance_minor, stated_at)

    # The owner's payee rule wins over the model for Head, type, tags and title.
    rule = await finance_service.find_payee_rule(db, user_id, extraction.counterparty)
    if rule is None:
        rule = await finance_service.find_payee_rule(db, user_id, extraction.merchant)
    reasons = list(assessment.reasons)
    if account is not None and assessment.account_last4 is None:
        reasons = _without(reasons, verify.NO_ACCOUNT)  # found by the sender's bank
    booking_type = assessment.booking_type
    if rule is not None:
        reasons = _without(reasons, verify.LOW_CONFIDENCE)
        if rule.direction and assessment.kind != "investment_confirmation":
            booking_type = rule.direction
            reasons = _without(reasons, verify.TYPE_UNCLEAR, verify.TYPE_CONFLICT)
            if assessment.direction is None:
                reasons.append(verify.TYPE_UNCLEAR)
            elif verify.type_conflicts(assessment.direction, booking_type):
                reasons.append(verify.TYPE_CONFLICT)
    history_head: str | None = None
    if (
        assessment.kind != "investment_confirmation"
        and "toll_key" not in assessment.extras
        and reasons
        and set(reasons) <= _HISTORY_REASONS
    ):
        # No owner rule (or a rule that left only these doubts): the payee's
        # posted history answers the way a rule would (``history``).
        rows = await history.posted_rows(db, user_id, extraction.counterparty, extraction.merchant)
        type_doubts = bool(set(reasons) & _HISTORY_TYPE_REASONS)
        if type_doubts and rule is None and _history_may_type(assessment, booking_type):
            found = history.habit(rows, set(context.heads.values()))
            if found is not None and not verify.type_conflicts(
                assessment.direction, found.booking_type
            ):
                booking_type, history_head = found.booking_type, found.head_id
                reasons = _without(reasons, *_HISTORY_TYPE_REASONS)
        if account is None and set(reasons) == {verify.NO_ACCOUNT}:
            paid_from = await history.habit_account(
                db,
                user_id,
                rows,
                booking_type=booking_type,
                account_kind=assessment.account_kind,
                institution=assessment.institution,
            )
            if paid_from is not None:
                account, account_last4 = paid_from, paid_from.last4
                reasons = _without(reasons, verify.NO_ACCOUNT)
    if (
        set(reasons) & _HISTORY_TYPE_REASONS
        and _plain_debit_is_spending(assessment)
        and not (rule is not None and rule.direction)
    ):
        # A proven debit is spending: it never asks its type, whatever else is open
        # (the other doubts stay). The owner's payee rule and history decided above;
        # own-money rules still run after this.
        booking_type = "expense"
        reasons = _without(reasons, *_HISTORY_TYPE_REASONS)
    if account is not None and account.discovered:
        # First: one "Yes, mine" posts every row that waits only on the account.
        reasons.insert(0, verify.NEW_ACCOUNT)
    head_id = rule.head_id if rule is not None and rule.head_id else None
    if head_id is None and history_head is not None:
        head_id = history_head
    if head_id is None and extraction.head:
        head_id = context.heads.get(extraction.head.lower())
    title = (rule.title if rule is not None and rule.title else None) or extraction.title
    tags = list(rule.tags) if rule is not None and rule.tags else list(extraction.tags)
    counterparty = extraction.counterparty
    if "wallet" in assessment.extras:
        # A wallet's own mail (#544): the payee it names titles the row.
        receipt_merchant = extraction.receipt.merchant if extraction.receipt else None
        title = title or extraction.merchant or receipt_merchant or counterparty
    if assessment.kind == "investment_confirmation" and assessment.sender_class == "investment":
        counterparty = assessment.institution or counterparty
    merchant = extraction.merchant
    if "wallet" in assessment.extras and not merchant and extraction.receipt is not None:
        merchant = extraction.receipt.merchant
    place = extraction.place
    reference_id = assessment.reference_id

    if "toll_key" in assessment.extras:
        # A FASTag toll (code read it): the plaza is the payee and the place, the
        # Head is Travel, and the toll's own key is its dedupe identity.
        plaza = assessment.extras.get("toll_plaza")
        pretty = fastag.pretty_plaza(plaza)
        reference_id = assessment.extras.get("toll_key") or f"{fastag.KEYLESS_PREFIX}{record.id}"
        merchant = pretty or merchant
        place = plaza or place
        if rule is None:
            head_id = context.heads.get(fastag.TOLL_HEAD.lower())
            title = f"Toll at {pretty}" if pretty else "Toll"
            tags = list(fastag.TOLL_TAGS)
            counterparty = pretty or counterparty

    return Resolution(
        account=account,
        account_last4=account_last4,
        rule=rule,
        reasons=reasons,
        booking_type=booking_type,
        head_id=head_id,
        title=title,
        tags=tags,
        counterparty=counterparty,
        merchant=merchant,
        place=place,
        reference_id=reference_id,
        day=assessment.occurred_on or await _local_day(db, user_id, record),
    )


def build_candidate(
    resolved: Resolution,
    extraction: EmailExtraction,
    assessment: verify.Assessment,
    context: OwnerContext,
    kind: str,
    open_reasons: list[str],
) -> ParsedCandidate:
    """The typed candidate the shared core books.

    The owner-facing question is deterministic, by reason (``pipeline.review_prompt``),
    never the model's text; only the account question is set here. The model's
    answers ride along when they pass the allowlist.
    """
    account = resolved.account
    stage_reason = open_reasons[0] if open_reasons else None
    question: str | None = None
    options: tuple[dict, ...] = ()
    if stage_reason == verify.NEW_ACCOUNT and account is not None:
        question = finance_service.account_review_question(account)
        options = tuple(finance_service.account_review_options())
    elif stage_reason:
        options = review_options(extraction, context, assessment.direction)
    return ParsedCandidate(
        parser_id="gmail-llm",
        parser_version=PROMPT_VERSION,
        kind=kind,
        amount_minor=assessment.amount_minor,
        merchant=resolved.merchant,
        occurred_on=assessment.occurred_on,
        account_last4=resolved.account_last4,
        account_kind=assessment.account_kind,
        reference_id=resolved.reference_id,
        trusted=assessment.sender_trusted and assessment.amount_verified,
        title=resolved.title,
        tags=tuple(resolved.tags),
        counterparty=resolved.counterparty,
        place=resolved.place,
        head_id=resolved.head_id,
        account_id=account.id if account is not None else None,
        account_institution=assessment.institution,
        account_tail=assessment.account_tail,
        stage_reason=stage_reason,
        stage_reasons=tuple(open_reasons),
        review_question=question,
        review_options=options,
    )


async def _propose_one_off(
    db: AsyncSession,
    user_id: str,
    resolved: Resolution,
    extraction: EmailExtraction,
    assessment: verify.Assessment,
) -> bool:
    """Capture's one-time proposal for an Expense (made once, at creation)."""
    amount = assessment.amount_minor or 0
    history: list[int] = []
    if resolved.head_id:
        history = await finance_service.head_monthly_spend(
            db, user_id, resolved.head_id, resolved.day, one_off.ONE_OFF_HISTORY_MONTHS
        )
    return one_off.propose_one_off(
        kind_hit=one_off.reads_one_time_kind(
            resolved.title, resolved.merchant, resolved.counterparty, *resolved.tags
        ),
        outlier=one_off.outlier(amount, history) if resolved.head_id else None,
        llm_hint=extraction.one_off,
    )


def _is_cashback_credit(resolved: Resolution, assessment: verify.Assessment, body: str) -> bool:
    """A credit on a card (or a wallet, #544), typed refund/income, whose own wording
    proves cashback.

    The owner's payee rule with a type wins; so does any own-money rule later,
    since a cashback credit is never "payment received" (see ``own_money``).
    """
    rule = resolved.rule
    return (
        resolved.booking_type in ("refund", "income")
        and assessment.direction == "credit"
        and (
            assessment.account_kind == "credit_card"
            or assessment.kind == "card_alert"
            or "wallet" in assessment.extras
        )
        and not (rule is not None and rule.direction)
        and cashback.says_cashback(body)
    )


async def _book(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    extraction: EmailExtraction,
    assessment: verify.Assessment,
    context: OwnerContext,
) -> tuple[pipeline.IngestOutcome, tuple[str, ...]]:
    """Resolve and book one proven money-moving email; returns the reasons kept."""
    resolved = await resolve(db, user_id, record, extraction, assessment, context)
    account, reasons, day = resolved.account, resolved.reasons, resolved.day

    def candidate(kind: str, open_reasons: list[str]) -> ParsedCandidate:
        return build_candidate(resolved, extraction, assessment, context, kind, open_reasons)

    if assessment.kind == "investment_confirmation":
        paired = await investments.pair_confirmation(
            db,
            user_id,
            record,
            candidate("investment", reasons),
            day=day,
            platform=resolved.counterparty,
        )
        if paired is not None:
            return paired, tuple(reasons)
        reasons.append(verify.INVESTMENT_UNPAIRED)
        reasons.sort(key=lambda reason: reason != verify.INVESTMENT_UNPAIRED)
        parsed = candidate("investment", reasons)
        return await pipeline.book_parsed(db, user_id, record, parsed), tuple(reasons)

    booking_type = resolved.booking_type
    if account is not None and assessment.direction == "debit" and booking_type in pipeline.OUTFLOW:
        completed = await investments.complete_staged_investment(
            db,
            user_id,
            record,
            candidate("investment", reasons),
            account=account,
            day=day,
            payees=[extraction.counterparty, extraction.merchant, extraction.title],
            debit_reasons=set(reasons),
        )
        if completed is not None:
            return completed, tuple(reasons)

    cashback_credit = _is_cashback_credit(resolved, assessment, own_money._body(record))  # noqa: SLF001
    if cashback_credit:
        booking_type = "refund"
    parsed = candidate(booking_type or "unknown", reasons)
    if cashback_credit:
        parsed = replace(parsed, cashback=True)
    if booking_type == "expense":
        parsed = replace(
            parsed, one_off=await _propose_one_off(db, user_id, resolved, extraction, assessment)
        )
    # Own money (#355): self-transfers, card bills and investment platforms are
    # decided by rule before the model's type, then the two legs of a move pair.
    return await own_money.book(
        db, user_id, record, parsed, assessment=assessment, account=account, rule=resolved.rule
    )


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
    extraction = places.ground_place(extraction, body)  # a place the email never states is dropped
    assessment = verify.assess(
        extraction,
        body=body,
        dkim_domain=record.dkim_domain,
        received_at=record.received_at,
        subject=record.subject,
    )
    status = {
        verify.IGNORE: "ignored",
        verify.EVIDENCE: "evidence",
        verify.RECEIPT: "receipt",
    }.get(assessment.action, "skipped")
    reasons = assessment.reasons
    transaction_id: str | None = None
    # The matcher reads the incoming alert's stated balance and template from its stored
    # evidence (``pipeline.stated_balance``), so write it before booking (#566); a failed
    # booking puts the earlier reading back.
    earlier_reading = record.extraction_encrypted
    record.extraction_encrypted = encrypt_body(
        json.dumps(
            {
                "prompt_version": PROMPT_VERSION,
                "model": model,
                "extraction": extraction.model_dump(mode="json"),
                "assessment": {**assessment.as_json(), "reasons": list(reasons)},
                "outcome": None,
            }
        )
    )
    try:
        if extraction.kind == "statement":
            await handle_statement(db, user_id, record, extraction)
    except BaseException:
        record.extraction_encrypted = earlier_reading
        raise
    if book and assessment.action in (verify.BOOK, verify.STAGE):
        try:
            outcome, reasons = await _book(db, user_id, record, extraction, assessment, context)
        except BaseException:
            record.extraction_encrypted = earlier_reading
            raise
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
    if "wallet" in assessment.extras:
        # A wallet's own mail (#544) is an alert, never a receipt waiting to enrich.
        record.kind = assessment.kind
        if status in ("posted", "staged") and assessment.direction == "debit":
            record.summary = amazon_pay.UNMATCHED_SUMMARY  # booked on the wallet itself
        elif assessment.amount_verified:
            record.summary = amazon_pay.summary(
                direction=assessment.direction,
                amount_minor=assessment.amount_minor,
                merchant=merchant,
            )
    record.parser_version = PROMPT_VERSION
    record.extraction_model = model[:120]
    record.parse_note = _note(assessment, status, reasons)
    record.parsed_at = pipeline.utcnow()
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
    await receipts.after_write(
        db,
        user_id,
        record,
        transaction_id=transaction_id if status in ("posted", "staged") else None,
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


def _claimable():
    stale = pipeline.utcnow() - STALE_CLAIM
    return or_(
        FinanceSourceRecord.parse_state == "pending",
        and_(
            FinanceSourceRecord.parse_state == "processing",
            FinanceSourceRecord.updated_at < stale,
        ),
    )


async def _release_stale(db: AsyncSession, user_id: str) -> None:
    """A claim a crashed pass left behind counts as a failed attempt."""
    stale = pipeline.utcnow() - STALE_CLAIM
    where = (
        FinanceSourceRecord.user_id == user_id,
        FinanceSourceRecord.parse_state == "processing",
        FinanceSourceRecord.updated_at < stale,
    )
    await db.execute(
        update(FinanceSourceRecord)
        .where(*where)
        .values(
            parse_attempts=FinanceSourceRecord.parse_attempts + 1,
            parse_state=case(
                (FinanceSourceRecord.parse_attempts + 1 >= MAX_ATTEMPTS, "failed"),
                else_="pending",
            ),
            parse_note=case(
                (
                    FinanceSourceRecord.parse_attempts + 1 >= MAX_ATTEMPTS,
                    "Extraction failed (interrupted pass).",
                ),
                else_=FinanceSourceRecord.parse_note,
            ),
            updated_at=pipeline.utcnow(),
        )
        .execution_options(synchronize_session=False)
    )


async def _claim(
    db: AsyncSession, user_id: str, limit: int, *, seen: set[str] | None = None
) -> list[FinanceSourceRecord]:
    """Claim up to ``limit`` records for this pass (newest first), atomically each.

    ``seen`` are records this pass already tried: a released failure waits for
    the next pass instead of being retried at once.
    """
    statement = select(FinanceSourceRecord.id).where(
        FinanceSourceRecord.user_id == user_id,
        FinanceSourceRecord.source == GMAIL_SOURCE,
        _claimable(),
    )
    if seen:
        statement = statement.where(FinanceSourceRecord.id.not_in(seen))
    result = await db.execute(
        statement
        # Newest first: the current month fills before the 24-month backlog.
        .order_by(
            FinanceSourceRecord.received_at.desc(), FinanceSourceRecord.created_at.desc()
        ).limit(limit)
    )
    claimed: list[str] = []
    for record_id in result.scalars().all():
        outcome = await db.execute(
            update(FinanceSourceRecord)
            .where(FinanceSourceRecord.id == record_id, _claimable())
            .values(parse_state="processing", updated_at=pipeline.utcnow())
            .execution_options(synchronize_session=False)
        )
        if outcome.rowcount == 1:
            claimed.append(record_id)
    if not claimed:
        return []
    rows = await db.execute(
        select(FinanceSourceRecord)
        .where(FinanceSourceRecord.id.in_(claimed))
        .order_by(FinanceSourceRecord.received_at.desc(), FinanceSourceRecord.created_at.desc())
        .execution_options(populate_existing=True)
    )
    return list(rows.scalars().all())


async def _note_failure(db: AsyncSession, user_id: str, record_id: str, error: Exception) -> None:
    """Release the claim: back to ``pending`` for the next pass, ``failed`` after 3."""
    record = await db.get(FinanceSourceRecord, record_id, populate_existing=True)
    if record is None or record.user_id != user_id or record.parse_state != "processing":
        return
    record.parse_attempts = (record.parse_attempts or 0) + 1
    if record.parse_attempts >= MAX_ATTEMPTS:
        record.parse_state = "failed"
        record.parse_note = f"Extraction failed ({type(error).__name__})."[:255]
        record.parsed_at = pipeline.utcnow()
    else:
        record.parse_state = "pending"
    await db.flush()


async def process_pending(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None = None,
    limit: int = PASS_LIMIT,
    time_budget: float = PASS_SECONDS,
    concurrency: int = CONCURRENCY,
    clock: Callable[[], float] = time.monotonic,
) -> ProcessReport:
    """One bounded extraction pass over an owner's pending Gmail evidence."""
    if user_id in _in_flight:
        return ProcessReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _process_pending(
            db,
            user_id,
            llm=llm,
            limit=limit,
            deadline=clock() + time_budget,
            concurrency=max(1, concurrency),
            clock=clock,
        )
    finally:
        _in_flight.discard(user_id)


async def _read(
    llm: LLMClient,
    item: PendingEmail,
    context: OwnerContext,
    user_id: str,
    gate: asyncio.Semaphore,
    calls: list,
) -> EmailExtraction | Exception:
    """One model call, outside any transaction; telemetry is buffered, not flushed."""
    async with gate:
        try:
            with telemetry.llm_call_scope(TELEMETRY_PURPOSE, user_id=user_id, sink=calls.append):
                return await extract_email(
                    llm,
                    sender=item.sender,
                    subject=item.subject,
                    received_at=item.received_at,
                    body=item.body,
                    heads=context.head_names,
                    rules=context.rules,
                    sender_class=item.sender_class,
                )
        except Exception as exc:  # noqa: BLE001 - one bad read costs one record
            return exc


async def _process_pending(
    db: AsyncSession,
    user_id: str,
    *,
    llm: LLMClient | None,
    limit: int,
    deadline: float,
    concurrency: int,
    clock: Callable[[], float],
) -> ProcessReport:
    report = ProcessReport()
    context: OwnerContext | None = None
    client: LLMClient | None = llm
    gate = asyncio.Semaphore(concurrency)
    seen: set[str] = set()
    await _release_stale(db, user_id)
    await receipts.backfill(db, user_id)
    await finance_service.retrip_owner(db, user_id)  # idempotent trip backfill (#361)
    await db.commit()
    model_reads = 0  # only model reads spend the per-pass cap; triage is nearly free
    settled_cap = limit * SETTLED_PER_READ
    while (
        model_reads < limit
        and report.processed + report.failed < settled_cap
        and clock() < deadline
    ):
        batch = await _claim(db, user_id, min(concurrency, limit - model_reads), seen=seen)
        if not batch:
            await db.commit()
            break
        seen.update(record.id for record in batch)
        if context is None:
            context = await owner_context(db, user_id)
        items: list[PendingEmail] = []
        for record in batch:
            body = _readable_body(record, report)
            if body is None:
                continue
            settled = triage_record(record, body)
            if settled is not None:
                outcome = await apply_triage(db, user_id, record, settled)
                report.processed += 1
                report.count(outcome.status)
                continue
            items.append(
                PendingEmail(
                    record_id=record.id,
                    sender=record.sender,
                    subject=record.subject,
                    received_at=record.received_at,
                    body=body,
                    sender_class=sender_class(record.dkim_domain),
                )
            )
        # Commit the claims and triage: the model calls must not hold the writer.
        await db.commit()
        if not items:
            continue
        model_reads += len(items)
        client = client or get_llm_client(settings.extraction_model)
        calls: list = []
        reads = await asyncio.gather(
            *(_read(client, item, context, user_id, gate, calls) for item in items)
        )
        for call in calls:
            db.add(LLMCall(**asdict(call)))
        model = model_name(client)
        for item, extraction in zip(items, reads, strict=True):
            await _write_one(db, user_id, item, extraction, model, context, report)
    # Rows booked before #355 get the own-money rules and pairing once.
    await own_money.backfill_once(db, user_id)
    # Payments to a lender booked before the loan account existed move to it once (#541).
    await own_money.loan_backfill_once(db, user_id)
    # Posted rows that look like own money or a repeated toll / card bill ask once.
    await own_money.hygiene_once(db, user_id)
    # Card refunds whose email proves cashback are flagged once.
    await own_money.cashback_once(db, user_id)
    # Bank balance notices settled as "other" before they were read set balances once.
    await balance_notice.backfill_once(db, user_id)
    # Rows booked before the real-data fixes are re-read once (no model call).
    from app.domains.finance.capture import requeue  # lazy: requeue builds on this module

    await requeue.requeue_once(db, user_id)
    logger.info(
        "finance email extraction user=%s processed=%d failed=%d outcomes=%s",
        user_id,
        report.processed,
        report.failed,
        report.by_status,
    )
    return report


def _readable_body(record: FinanceSourceRecord, report: ProcessReport) -> str | None:
    if not record.raw_body_encrypted:
        record.parse_state = "failed"
        record.parse_note = "No stored email body."
        report.failed += 1
        return None
    try:
        return decrypt_body(record.raw_body_encrypted)
    except Exception:  # noqa: BLE001 - a rotated secret leaves unreadable evidence
        record.parse_state = "failed"
        record.parse_note = "Stored email cannot be decrypted."
        report.failed += 1
        return None


async def _write_one(
    db: AsyncSession,
    user_id: str,
    item: PendingEmail,
    extraction: EmailExtraction | Exception,
    model: str,
    context: OwnerContext,
    report: ProcessReport,
) -> None:
    """Write one email's result and commit it on its own (writes stay serial)."""
    if isinstance(extraction, Exception):
        logger.warning(
            "finance email extraction failed user=%s record=%s error=%s",
            user_id,
            item.record_id,
            type(extraction).__name__,
        )
        await _note_failure(db, user_id, item.record_id, extraction)
        await db.commit()
        report.failed += 1
        return
    try:
        record = await db.get(FinanceSourceRecord, item.record_id, populate_existing=True)
        if record is None or record.parse_state != "processing":
            report.count("skipped")
            await db.commit()
            return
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
        return
    report.processed += 1
    report.count(outcome.status)


async def process_all_pending(*, limit: int = PASS_LIMIT) -> dict[str, int]:
    """Scheduler target: one bounded pass per owner with pending Gmail evidence.

    One session and commit per owner; a failure for one owner is logged and
    swallowed so it never stops the others.
    """
    from app.core.db import async_session

    async with async_session() as db:
        result = await db.execute(
            select(FinanceSourceRecord.user_id)
            .where(FinanceSourceRecord.source == GMAIL_SOURCE, _claimable())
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

    Then the CAS holdings import (#359) reads the statements ``handle_statement``
    queued, outside any write transaction; it also discovers CAS mail the pass
    has not routed yet (by subject or attachment name). After the card statements,
    the naming pass (``card_names``, #563) names cards from their own mail and asks
    about the rest in the bell.
    """
    try:
        await process_pending(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance email extraction after sync failed user=%s", user_id)
    await debit_card_repair.run_once(db, user_id)  # #566: once per owner, never raises
    try:
        await cas_import.process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance cas import after sync failed user=%s", user_id)
    try:
        await card_statements.process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance card statements after sync failed user=%s", user_id)
    try:
        # Cards get their real names from their own mail; the rest are asked
        # about in the bell (#563). Lazy: card_names builds on the capture modules.
        from app.domains.finance import card_names

        await card_names.run_naming_pass(db, user_id)
        await db.commit()
    except Exception:  # noqa: BLE001
        await db.rollback()
        logger.exception("finance card names after sync failed user=%s", user_id)
    try:
        await loan_report.process_statements(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance loan reports after sync failed user=%s", user_id)
