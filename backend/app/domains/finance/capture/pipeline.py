"""The evidence-first capture pipeline: store → parse → classify → match → book/stage.

One raw capture becomes exactly one immutable source record. The parser (for
email: the model reading plus code verification, #354) produces a typed
candidate; the matcher decides whether it is a duplicate of an existing row
(strong/medium), and only a trusted, complete, non-duplicate parse is
auto-booked as ``posted``. Everything else with a proven amount is staged as a
``needs_review`` ledger row carrying one owner-facing question and up to three
one-tap answers — the inline review in the Money feed. A staged row counts
nowhere until it is answered. Review decisions materialise through the
canonical finance service, so they emit the ``finance`` effect and stay
ordinary ledger writes (ADR-0055).

The core is source-agnostic: :func:`ingest_parsed` stores the evidence and books
it; :func:`book_parsed` books a candidate against evidence that is already
stored (the Gmail sync stores evidence first, #353).

Nothing in this module calls a model, and no raw body is ever logged or read by
a report.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.effects import EffectResource, write_effect
from app.core.time import user_tz
from app.domains.finance import service as finance_service
from app.domains.finance.capture import amazon_pay, fastag, hygiene
from app.domains.finance.capture.accounts import at_institution
from app.domains.finance.capture.candidate import (
    BOOKABLE_KINDS,
    ParsedCandidate,
    normalize_merchant,
    suggest_head_name,
)
from app.domains.finance.capture.crypto import decrypt_body, encrypt_body
from app.domains.finance.capture.models import (
    CANDIDATE_KINDS,
    FinanceCaptureCandidate,
    FinanceSourceRecord,
)
from app.domains.finance.models import FAMILY, FinanceAccount, FinanceHead, FinanceTransaction
from app.domains.finance.money import format_inr

logger = logging.getLogger(__name__)

IMPORT_REVIEW_NOTE = "Imported from your message history."

# How far apart two senders' alerts for the same toll or card bill may land and still be
# asked about as one payment (a FASTag alert and its UPI debit can straddle midnight).
PAIR_WINDOW_DAYS = 1

AUTO_POSTED = "auto_posted"
CHOSEN = "approved"
MERGED = "merged"
STAGED = "staged"
IGNORED = "ignored"

# Why a candidate stages (the core's own reasons; a source may pass others via
# ``ParsedCandidate.stage_reason``).
REASON_DUPLICATE = "possible_duplicate"
REASON_UNTRUSTED = "untrusted"
REASON_NO_ACCOUNT = "no_account"
REASON_NO_AMOUNT = "no_amount"
REASON_TYPE_UNCLEAR = "type_unclear"


# Matching is by flow, not exact type: a row the owner (or a rule) retyped from
# expense to transfer still dedupes the bank's second alert of the same money.
OUTFLOW = ("expense", "transfer", "investment")
INFLOW = ("income", "refund")


def flow_of(direction: str | None) -> tuple[str, ...]:
    return INFLOW if direction in INFLOW else OUTFLOW


def _same_flow_rows(direction: str | None, flow: str | None = None) -> ColumnElement[bool]:
    """Rows on the same side of the money as ``direction`` (a family ``direction``
    is on the side its ``flow`` says); a family row is matched by its own ``flow``."""
    if direction == FAMILY:
        side = finance_service.side_of_direction(FAMILY, flow)
    else:
        side = "in" if direction in INFLOW else "out"
    return or_(
        FinanceTransaction.direction.in_(INFLOW if side == "in" else OUTFLOW),
        and_(FinanceTransaction.direction == FAMILY, FinanceTransaction.flow == side),
    )


def utcnow() -> datetime:
    """Naive UTC now, the schema's timestamp convention (one helper for capture)."""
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


async def candidate_for_source(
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
        .outerjoin(
            FinanceTransaction, FinanceTransaction.id == FinanceCaptureCandidate.transaction_id
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.status == STAGED,
            # A row answered in the feed leaves its candidate "staged"; once its
            # transaction is posted or deleted the candidate is not a question.
            or_(
                FinanceCaptureCandidate.transaction_id.is_(None),
                and_(
                    FinanceTransaction.status != "posted",
                    FinanceTransaction.deleted_at.is_(None),
                ),
            ),
        )
        .order_by(FinanceCaptureCandidate.created_at.desc(), FinanceCaptureCandidate.id)
        .limit(min(max(limit, 1), 200))
    )
    return list(result.tuples().all())


# --- Resolution helpers -------------------------------------------------------


async def _resolve_account(
    db: AsyncSession, user_id: str, parsed: ParsedCandidate
) -> FinanceAccount | None:
    if parsed.account_id:
        return await finance_service.get_account(db, user_id, parsed.account_id)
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
    if parsed.head_id:
        return await finance_service.get_head(db, user_id, parsed.head_id)
    name = suggest_head_name(parsed.merchant or parsed.counterparty)
    if name is None:
        return None
    return await finance_service.resolve_head(db, user_id, name=name, create=False)


# --- Review questions -----------------------------------------------------------

REASON_NEW_ACCOUNT = "new_account"
# Doubts about the type only: the model's options may fill a free slot.
TYPE_REASONS = frozenset({"type_unclear", "type_conflict", "low_confidence"})
_AMOUNT_REASONS = frozenset({"amount_unanchored", "amount_ambiguous"})
_OUTGOING_ANSWERS = (
    ("Spending", "expense"),
    ("Moved to my account", "transfer"),
    ("Investment", "investment"),
)
_INCOMING_ANSWERS = (
    ("Income", "income"),
    ("Moved from my account", "transfer"),
    ("Refund", "refund"),
)
# "No, same one" removes the row (the service soft-deletes it; the feed offers undo).
DUPLICATE_SAME = "same"


def account_label(account: FinanceAccount) -> str:
    return f"{account.name} ••{account.last4}" if account.last4 else account.name


_BUSINESS_WORDS_RE = re.compile(
    r"\b(?:pvt|private|ltd|limited|llp|inc|co|corp|company|store|stores|mart|shop|enterprises?"
    r"|services?|solutions?|technologies|tech|bank|finance|financial|fuels?|petroleum|foods?"
    r"|restaurant|cafe|hotel|hotels|traders?|trading|constructions?|industries|agency|agencies"
    r"|centre|center|medical|pharmacy|hospital|clinic|motors|travels?|toll|plaza|amazon|flipkart"
    r"|swiggy|zomato|google|apple|netflix|paytm|phonepe|razorpay|billdesk|cred|insurance|mf"
    r"|fund|securities|broking|ventures|digital|online|retail|supermarket|bazaar|electricals?"
    r"|mobiles?|telecom|airtel|jio|vodafone|electricity|water|gas|school|college|university"
    r"|tea|coffee|stall|juice|bakery|bakers|sweets|dhaba|tiffins?|canteen|kirana|general|snacks"
    r"|chicken|mutton|fruits?|vegetables?|dairy|milk|tailors?|salon|saloon|parlour|laundry)\b",
    re.IGNORECASE,
)


# Shop QR / acquirer handles and petrol-pump names: a merchant, never a person.
# A personal VPA is a name or a phone number (``asha.rao@okhdfcbank``,
# ``9876543210@ybl``) and matches none of these.
_MERCHANT_HANDLE_RES = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"^paytmqr",  # Paytm shop QR (paytmqr2810...@paytm)
        r"^paytm\.s\w",  # Paytm merchant handle (paytm.s1ab...@pty)
        r"^bharatpe",  # BharatPe QR (bharatpe09...@yesbankltd)
        r"^q\d{6,}@",  # PhonePe merchant QR (Q123456789@ybl)
        r"^mab\.",  # Axis/Amazon-Pay style merchant acquirer (MAB.037...@axl)
        r"^gpay-\d{6,}@",  # Google Pay for Business (gpay-1123...@okbizaxis)
        r"@okbiz\w*$",  # Google Pay for Business bank suffixes (okbizaxis, okbizicici)
        r"^yespay[.\w-]*@",  # Yes Bank merchant acquiring
        r"^pos[.\-_]?\d",  # card-machine style handles
        r"\bfilling station\b",  # a petrol pump named in full
    )
)


def looks_like_merchant_handle(payee: str | None) -> bool:
    """A shop QR, acquirer handle or petrol pump: a merchant, not someone to ask about."""
    return bool(payee) and any(pattern.search(payee or "") for pattern in _MERCHANT_HANDLE_RES)


def looks_like_person(payee: str | None) -> bool:
    """A UPI handle, or a short name with no business word and no digits, may be a person."""
    if not payee:
        return False
    if looks_like_merchant_handle(payee):
        return False
    if "@" in payee:
        return not _BUSINESS_WORDS_RE.search(payee)
    words = re.findall(r"[A-Za-z]+", payee)
    if not 1 < len(words) <= 8 or re.search(r"\d", payee):
        return False
    return not _BUSINESS_WORDS_RE.search(payee)


@dataclass(frozen=True)
class ExpenseFacts:
    """Everything known about one expense, for the "is it the same one?" question."""

    amount_minor: int | None
    payee: str | None
    day: date | None
    account_id: str | None = None
    account_last4: str | None = None
    source: str | None = None
    reference: str | None = None
    head_id: str | None = None
    title: str | None = None
    note: str | None = None


QUESTION_LIMIT = 500  # the review_question column
_SOURCE_NAMES = {
    "gmail": "Gmail",
    "sms": "SMS",
    "phone": "Phone",
    "manual": "Manual",
    "import": "Import",
}
_AUTO_DUPLICATE_NOTES = ("Possible duplicate — review before booking.", "Possible duplicate.")


def facts_of_candidate(
    candidate: FinanceCaptureCandidate, parsed: ParsedCandidate, payee: str | None
) -> ExpenseFacts:
    return ExpenseFacts(
        amount_minor=candidate.amount_minor,
        payee=payee,
        day=candidate.occurred_on,
        account_id=candidate.account_id or parsed.account_id,
        account_last4=candidate.account_last4 or parsed.account_tail,
        source=candidate.source,
        reference=candidate.reference_id,
        head_id=candidate.suggested_head_id or parsed.head_id,
        title=parsed.title,
        note=parsed.note,
    )


async def facts_of_transaction(
    db: AsyncSession, user_id: str, row: FinanceTransaction
) -> ExpenseFacts:
    """A ledger row's facts; its reference comes from the capture that booked it."""
    reference = (
        (
            await db.execute(
                select(FinanceCaptureCandidate.reference_id)
                .where(
                    FinanceCaptureCandidate.user_id == user_id,
                    FinanceCaptureCandidate.transaction_id == row.id,
                    FinanceCaptureCandidate.reference_id.is_not(None),
                )
                .order_by(FinanceCaptureCandidate.created_at)
            )
        )
        .scalars()
        .first()
    )
    return ExpenseFacts(
        amount_minor=row.amount_minor,
        payee=row.merchant or row.counterparty,
        day=row.occurred_on,
        account_id=row.account_id,
        source=row.source,
        reference=reference,
        head_id=row.head_id,
        title=row.title,
        note=row.note,
    )


def _clean_note(note: str | None) -> str | None:
    text = note or ""
    for auto in _AUTO_DUPLICATE_NOTES:
        # Only the system's own prefix or suffix, never the same words inside the owner's text.
        text = text.strip().removeprefix(auto).removesuffix(auto)
    return " ".join(text.split()) or None


async def _describe(
    db: AsyncSession, user_id: str, facts: ExpenseFacts, *, with_year: bool
) -> dict[str, str]:
    """The known fields as short strings, in display order; unknown ones are absent."""
    parts: dict[str, str] = {}
    if facts.amount_minor is not None:
        parts["amount"] = format_inr(facts.amount_minor)
    if facts.payee:
        parts["payee"] = facts.payee
    if facts.day:
        year = f" {facts.day.year}" if with_year else ""
        parts["date"] = f"{facts.day.day} {facts.day:%b}{year}"
    account = (
        await finance_service.get_account(db, user_id, facts.account_id)
        if facts.account_id
        else None
    )
    if account is not None:
        parts["account"] = account_label(account)
    elif facts.account_last4:
        parts["account"] = f"••{facts.account_last4}"
    if facts.source:
        parts["source"] = _SOURCE_NAMES.get(facts.source, facts.source)
    if facts.reference:
        parts["reference"] = f"Ref {facts.reference}"
    if facts.head_id:
        head = await db.get(FinanceHead, facts.head_id)
        if head is not None and head.user_id == user_id:
            parts["head"] = head.name
    if facts.title:
        parts["title"] = facts.title
    if note := _clean_note(facts.note):
        parts["note"] = f"“{note}”"
    return parts


def _fit(question: str, this: dict[str, str], earlier: dict[str, str]) -> str:
    """Both lines under the column limit: notes shrink first, then the optional
    fields go; amount, payee, date and account stay."""

    def render(note_cap: int | None, dropped: tuple[str, ...]) -> str:
        lines = []
        for label, parts in (("This one", this), ("Earlier", earlier)):
            shown = []
            for key, value in parts.items():
                if key in dropped:
                    continue
                if key == "note":
                    if note_cap == 0:
                        continue
                    if note_cap is not None and len(value) > note_cap:
                        value = value[: max(note_cap - 2, 1)].rstrip() + "…”"
                shown.append(value)
            lines.append(f"{label}: {' · '.join(shown)}")
        return "\n".join([question, *lines])

    for cap in (None, 60, 30, 10, 0):
        text = render(cap, ())
        if len(text) <= QUESTION_LIMIT:
            return text
    dropped: tuple[str, ...] = ()
    for key in ("title", "head", "reference", "source"):
        dropped += (key,)
        text = render(0, dropped)
        if len(text) <= QUESTION_LIMIT:
            return text
    return text[: QUESTION_LIMIT - 1] + "…"


async def duplicate_question(
    db: AsyncSession,
    user_id: str,
    question: str,
    *,
    this: ExpenseFacts,
    earlier: FinanceTransaction | str | None,
) -> str:
    """The possible-duplicate question followed by a "This one" and an "Earlier" line."""
    if isinstance(earlier, str):
        earlier = await finance_service.get_transaction(db, user_id, earlier)
    if earlier is None:
        return question
    earlier_facts = await facts_of_transaction(db, user_id, earlier)
    with_year = bool(this.day and earlier_facts.day and this.day.year != earlier_facts.day.year)
    return _fit(
        question,
        await _describe(db, user_id, this, with_year=with_year),
        await _describe(db, user_id, earlier_facts, with_year=with_year),
    )


async def earlier_of(
    db: AsyncSession, user_id: str, row: FinanceTransaction
) -> FinanceTransaction | None:
    """The earlier expense a waiting row may repeat, found again by the capture matcher."""
    candidate = (
        (
            await db.execute(
                select(FinanceCaptureCandidate)
                .where(
                    FinanceCaptureCandidate.user_id == user_id,
                    FinanceCaptureCandidate.transaction_id == row.id,
                )
                .order_by(FinanceCaptureCandidate.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    if candidate is None:
        return None
    match = await _find_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=candidate.id,
        exclude_transaction_id=row.id,
        direction=row.direction,
        flow=row.flow,
    )
    if match.kind == "none" or not match.transaction_id:
        return None
    return await finance_service.get_transaction(db, user_id, match.transaction_id)


async def row_duplicate_question(
    db: AsyncSession,
    user_id: str,
    question: str | None,
    row: FinanceTransaction,
    *,
    earlier: FinanceTransaction | str | None = None,
) -> str | None:
    """A waiting row's duplicate question with both expenses laid out (re-finds the
    earlier one unless the caller already has it)."""
    if question is None:
        return None
    other = earlier if earlier is not None else await earlier_of(db, user_id, row)
    return await duplicate_question(
        db,
        user_id,
        question,
        this=await facts_of_transaction(db, user_id, row),
        earlier=other,
    )


def review_prompt(
    reason: str | None,
    *,
    amount_minor: int,
    payee: str | None,
    direction: str,
    day: date | None,
    accounts: list[FinanceAccount] | None = None,
) -> tuple[str, list[dict]]:
    """The one deterministic, short question for a staged row, by its first reason.

    Never the model's text: amounts are formatted by code (Indian grouping, ₹).
    The account question ("Is HDFC Bank ••2210 yours?") and the own-money ones
    (#355) are asked by their own helpers; this covers the rest. Every patch
    passes the service's review-option allowlist.
    """
    amount = format_inr(amount_minor)
    incoming = direction in ("income", "refund")
    payee_part = f" {'from' if incoming else 'to'} {payee}" if payee else ""
    lead = f"{amount}{payee_part}"
    if reason == REASON_DUPLICATE:
        when = f" on {day.day} {day:%b}" if day else ""
        return (
            f"{lead} again{when} — a separate payment?",
            [
                {"label": "Yes, separate", "patch": {}},
                {"label": "No, same one", "patch": {"duplicate_answer": DUPLICATE_SAME}},
            ],
        )
    if reason == REASON_NO_ACCOUNT and accounts:
        verb = "received" if incoming else "paid"
        return (
            f"Which account {verb} {lead}?",
            [
                {"label": account_label(account), "patch": {"account_id": account.id}}
                for account in accounts[:3]
            ],
        )
    if reason in (REASON_NO_ACCOUNT, REASON_UNTRUSTED):
        return f"Is {lead} yours?", [{"label": "Yes, it's mine", "patch": {}}]
    if reason in _AMOUNT_REASONS:
        return f"Check the amount: {lead}?", [{"label": "Yes, that's right", "patch": {}}]
    if reason == "failure_language":
        return f"{lead} — did it go through?", [{"label": "Yes, it went through", "patch": {}}]
    if reason == "promo_says_spent":
        return (
            f"Did you spend {lead}? It came in a promotional email.",
            [{"label": "Yes, I spent it", "patch": {"direction": "expense"}}],
        )
    if reason == "investment_unpaired":
        return (
            f"Did {lead} go into an investment?",
            [
                {"label": "Yes, invested", "patch": {"direction": "investment"}},
                {"label": "No, an expense", "patch": {"direction": "expense"}},
            ],
        )
    if looks_like_person(payee):
        # A person may be family: "Family" is one of the answers (it keeps the side).
        side = "credit" if incoming else "debit"
        noun = "income" if incoming else "spending"
        return (
            f"{lead} — {noun}, family or money moved?",
            finance_service.person_payee_review_options(side, current=direction),
        )
    if incoming:
        return (
            f"{lead} — income or money moved?",
            [{"label": label, "patch": {"direction": kind}} for label, kind in _INCOMING_ANSWERS],
        )
    return (
        f"{lead} — spending or money moved?",
        [{"label": label, "patch": {"direction": kind}} for label, kind in _OUTGOING_ANSWERS],
    )


def with_model_options(options: list[dict], extra: list[dict] | tuple[dict, ...]) -> list[dict]:
    """The deterministic answers, then the model's (already allowlisted) ones in
    any free slot, never two answers with the same patch."""
    merged = list(options)
    for option in extra:
        if len(merged) >= 3:
            break
        if all(option.get("patch") != kept.get("patch") for kept in merged):
            merged.append(option)
    return merged


async def answer_accounts(
    db: AsyncSession,
    user_id: str,
    kind: str | None = None,
    institution: str | None = None,
    tail: str | None = None,
) -> list[FinanceAccount]:
    """The owner's confirmed accounts a "Which account paid …?" may offer (≤ 3).

    Only those at the sender's ``institution`` when it has any of that kind, those
    ending with the body's masked ``tail`` first.
    """
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.is_archived.is_(False),
            FinanceAccount.discovered.is_(False),
            FinanceAccount.kind.in_(("bank", "credit_card", "wallet")),
        )
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    rows = list(result.scalars().all())
    if kind and any(row.kind == kind for row in rows):
        rows = [row for row in rows if row.kind == kind]
    if institution:
        local = [row for row in rows if at_institution(row, institution)]
        rows = local or rows
    order = {"bank": 0, "credit_card": 1, "wallet": 2}
    return sorted(
        rows,
        key=lambda row: (not (tail and (row.last4 or "").endswith(tail)), order.get(row.kind, 3)),
    )[:3]


# --- Matching -----------------------------------------------------------------


def _merchants_match(left: str | None, right: str | None) -> bool:
    a, b = normalize_merchant(left), normalize_merchant(right)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _row_matches_payee(row: FinanceTransaction, payee: str | None) -> bool:
    return _merchants_match(row.merchant, payee) or _merchants_match(row.counterparty, payee)


_PAYMENT_REFERENCE_RE = re.compile(r"^(?=.*\d)[A-Za-z0-9]{6,}$")


def _payment_reference(value: str | None) -> str | None:
    """A UPI RRN / card auth or transaction reference, normalised; else None.

    Toll keys and other synthetic keys (``fastag.*``) are not payment references.
    """
    if not value or fastag.is_toll_key(value) or fastag.is_keyless(value):
        return None
    cleaned = value.strip().upper()
    return cleaned if _PAYMENT_REFERENCE_RE.match(cleaned) else None


async def _without_distinct_reference(
    db: AsyncSession,
    user_id: str,
    reference_id: str | None,
    rows: list[FinanceTransaction],
) -> list[FinanceTransaction]:
    """Drop the rows that carry a payment reference different from the candidate's.

    Only when both sides carry one; a side without a reference proves nothing.
    """
    mine = _payment_reference(reference_id)
    if mine is None or not rows:
        return rows
    result = await db.execute(
        select(FinanceCaptureCandidate.transaction_id, FinanceCaptureCandidate.reference_id).where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id.in_([row.id for row in rows]),
        )
    )
    theirs: dict[str, set[str]] = {}
    for transaction_id, other in result.all():
        ref = _payment_reference(other)
        if ref is not None:
            theirs.setdefault(transaction_id, set()).add(ref)
    return [row for row in rows if not theirs.get(row.id) or mine in theirs[row.id]]


def _stored_json(record: FinanceSourceRecord | None) -> dict:
    if record is None or not record.extraction_encrypted:
        return {}
    try:
        data = json.loads(decrypt_body(record.extraction_encrypted))
    except Exception:  # noqa: BLE001 - unreadable evidence states nothing
        return {}
    return data if isinstance(data, dict) else {}


def stated_balance(record: FinanceSourceRecord | None) -> int | None:
    """The available / after balance a stored alert states and code verified, else ``None``.

    Read from the record's stored extraction (its assessment); never the model's say-so.
    """
    assessment = _stored_json(record).get("assessment") or {}
    value = assessment.get("balance_minor")
    return value if assessment.get("balance_verified") and isinstance(value, int) else None


def _template(record: FinanceSourceRecord | None) -> tuple[str, str, str] | None:
    """What kind of mail an alert is: sender address, mail kind, subject without digits.

    Two alerts of one template state the same figure measured the same way, so their
    balances compare; a card's "available balance on your card" against an account
    alert's balance, or a rounded one against an exact one, do not.
    """
    if record is None or not record.sender or not record.subject:
        return None
    data = _stored_json(record)
    kind = (data.get("assessment") or {}).get("kind") or (data.get("extraction") or {}).get("kind")
    if not kind:
        return None
    sender = re.search(r"[\w.+-]+@[\w.-]+", record.sender)
    subject = re.sub(r"[\d\W_]+", " ", record.subject).strip().lower()
    return ((sender.group(0) if sender else record.sender).lower(), str(kind), subject)


def evidence_proves_separate(
    mine: FinanceSourceRecord | None, theirs: FinanceSourceRecord | None
) -> bool:
    """Two alerts of the same template whose verified stated balances differ are two
    transactions, whoever merged them (#566). The caller checks the account is a bank's."""
    template = _template(mine)
    if template is None or template != _template(theirs):
        return False
    a, b = stated_balance(mine), stated_balance(theirs)
    return a is not None and b is not None and a != b


async def _record_for_row(
    db: AsyncSession, user_id: str, row: FinanceTransaction
) -> FinanceSourceRecord | None:
    if not row.external_ref:
        return None
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.source == row.source,
            FinanceSourceRecord.external_message_id == row.external_ref,
        )
    )
    return result.scalar_one_or_none()


async def _without_separate_evidence(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    rows: list[FinanceTransaction],
) -> list[FinanceTransaction]:
    """Drop the rows the mail evidence proves are another transaction (#566).

    On a bank account, two alerts of one sender and template that each state a verified
    balance and differ are two transactions, with the same amount, day and payee. Read
    from the candidate's own source record, so every caller gets the rule.
    """
    if not rows or not candidate.account_id or not candidate.source_record_id:
        return rows
    account = await finance_service.get_account(db, user_id, candidate.account_id)
    mine = await db.get(FinanceSourceRecord, candidate.source_record_id)
    if account is None or account.kind != "bank" or stated_balance(mine) is None:
        return rows
    kept = []
    for row in rows:
        theirs = await _record_for_row(db, user_id, row)
        if not evidence_proves_separate(mine, theirs):
            kept.append(row)
    return kept


async def _find_exact_match(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    *,
    exclude_candidate_id: str,
    exclude_transaction_id: str | None = None,
    direction: str | None = None,
    flow: str | None = None,
    split_by_evidence: bool = True,
) -> MatchResult:
    """Strong = same real payment; medium = possible duplicate (must be reviewed).

    ``flow`` is the side of a ``family`` ``direction`` (a family row has no
    side in its type).

    ``direction`` lets an explicit accept override choose which side of a
    same-amount pair (e.g. an unknown candidate accepted as income) is matched;
    ``exclude_transaction_id`` keeps a staged row from matching itself.

    A reference id is the strongest evidence, but only for the same amount (a
    reused or mis-read reference must not merge two different payments). Without
    one, the same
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
        for matched_candidate in result.scalars().all():
            if matched_candidate.transaction_id == exclude_transaction_id:
                continue
            duplicate = await finance_service.get_transaction(
                db, user_id, matched_candidate.transaction_id or ""
            )
            if duplicate is not None and duplicate.amount_minor == candidate.amount_minor:
                return MatchResult(
                    kind="strong",
                    transaction_id=duplicate.id,
                    reason="same payment reference",
                )

    keyless_toll = fastag.is_keyless(candidate.reference_id)
    if fastag.is_toll_key(candidate.reference_id) and not keyless_toll:
        # A return trip pays the same plaza the same amount the same day: a toll
        # is the same charge only by its own key, never by amount and day.
        return MatchResult(kind="none")
    if candidate.amount_minor is None or candidate.occurred_on is None:
        return MatchResult(kind="none")

    statement = select(FinanceTransaction).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.deleted_at.is_(None),
        _same_flow_rows(direction or candidate.direction, flow),
        FinanceTransaction.amount_minor == candidate.amount_minor,
        FinanceTransaction.occurred_on == candidate.occurred_on,
    )
    if candidate.account_id:
        statement = statement.where(FinanceTransaction.account_id == candidate.account_id)
    if exclude_transaction_id:
        statement = statement.where(FinanceTransaction.id != exclude_transaction_id)
    rows = list((await db.execute(statement.order_by(FinanceTransaction.created_at))).scalars())
    if split_by_evidence:
        rows = await _without_separate_evidence(db, user_id, candidate, rows)
    if not rows:
        return MatchResult(kind="none")

    if keyless_toll:
        # No key to tell two tolls apart: the same tag, plaza, amount and day may
        # be a repeat alert or a return trip, so the owner is asked; never merged.
        for row in rows:
            if _row_matches_payee(row, candidate.merchant):
                return MatchResult(
                    kind="medium",
                    transaction_id=row.id,
                    reason="same tag, plaza, amount and day; possible duplicate",
                )
        return MatchResult(kind="none")
    for row in rows:
        if _row_matches_payee(row, candidate.merchant):
            return MatchResult(
                kind="strong",
                transaction_id=row.id,
                reason="same account, amount, day and merchant",
            )
    # Same amount and day, no merchant agreement: a repeat only when nothing
    # proves them two payments. Two different payment references do.
    rows = await _without_distinct_reference(db, user_id, candidate.reference_id, rows)
    if not rows:
        return MatchResult(kind="none")
    return MatchResult(
        kind="medium",
        transaction_id=rows[0].id,
        reason="same amount and day; possible duplicate",
    )


async def _find_match(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    *,
    exclude_candidate_id: str,
    exclude_transaction_id: str | None = None,
    direction: str | None = None,
    flow: str | None = None,
    split_by_evidence: bool = True,
) -> MatchResult:
    """The exact match (:func:`_find_exact_match`), else a *related* repeat (a medium
    match, so the owner is asked): the same toll seen by FASTag and by UPI, or the
    same card bill seen via CRED and via the bank."""
    exact = await _find_exact_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=exclude_candidate_id,
        exclude_transaction_id=exclude_transaction_id,
        direction=direction,
        flow=flow,
        split_by_evidence=split_by_evidence,
    )
    if exact.kind != "none":
        return exact
    return await _find_related_repeat(
        db,
        user_id,
        candidate,
        exclude_transaction_id=exclude_transaction_id,
        direction=direction,
        flow=flow,
    )


async def _find_related_repeat(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    *,
    exclude_transaction_id: str | None,
    direction: str | None,
    flow: str | None,
) -> MatchResult:
    """Tolls and card bills that two senders report once each (never merged: asked),
    and an Amazon Pay payment with its bank or card charge (merged on a name match).

    * **Amazon Pay** (#544, :func:`amazon_pay.find_pair`): the same spend within
      :data:`PAIR_WINDOW_DAYS`, one side on the Amazon Pay wallet and the other on a
      bank or card account. When the charge names Amazon Pay or the merchant it is
      one payment (strong: the Amazon mail joins the bank row, or the wallet row folds
      onto the bank account, ``FOLD_REASON``); else the newer row asks.

    * **Toll**: a FASTag toll (the tag's own alert, account kind ``wallet``) and the
      same amount within :data:`PAIR_WINDOW_DAYS` on another account that names a toll /
      plaza (the UPI or card side), either arriving first. Only across channels: two
      FASTag rows are a return trip or a repeat, never this pair.
    * **Card bill**: the same amount within :data:`PAIR_WINDOW_DAYS` on another
      payee/account when both read as a card bill (CRED vs the bank's own alert).
    """
    if candidate.amount_minor is None or candidate.occurred_on is None:
        return MatchResult(kind="none")
    if (direction or candidate.direction) == "expense":
        # An Amazon Pay payment and its bank or card charge (#544, ``amazon_pay``).
        paired = await amazon_pay.find_pair(
            db,
            user_id,
            amount_minor=candidate.amount_minor,
            occurred_on=candidate.occurred_on,
            account_id=candidate.account_id,
            names=[candidate.merchant],
            window_days=PAIR_WINDOW_DAYS,
            exclude_transaction_id=exclude_transaction_id,
        )
        if paired is not None:
            kind, transaction_id, reason = paired
            return MatchResult(
                kind="strong" if kind == "fold" else kind,
                transaction_id=transaction_id,
                reason=reason,
            )
    keyed = fastag.is_toll_key(candidate.reference_id)
    reads_toll = keyed or hygiene.reads_toll(candidate.merchant)
    reads_bill = hygiene.reads_card_bill(candidate.merchant)
    if not (reads_toll or reads_bill):
        return MatchResult(kind="none")
    window = PAIR_WINDOW_DAYS
    statement = select(FinanceTransaction).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.deleted_at.is_(None),
        _same_flow_rows(direction or candidate.direction, flow),
        FinanceTransaction.amount_minor == candidate.amount_minor,
        FinanceTransaction.occurred_on >= candidate.occurred_on - timedelta(days=window),
        FinanceTransaction.occurred_on <= candidate.occurred_on + timedelta(days=window),
    )
    if exclude_transaction_id:
        statement = statement.where(FinanceTransaction.id != exclude_transaction_id)
    rows = list((await db.execute(statement.order_by(FinanceTransaction.created_at))).scalars())
    if not rows:
        return MatchResult(kind="none")
    wallets = {
        account_id
        for account_id in (
            await db.execute(
                select(FinanceAccount.id).where(
                    FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet"
                )
            )
        ).scalars()
    }
    candidate_wallet = keyed or candidate.account_id in wallets
    for row in rows:
        same_account = row.account_id is not None and row.account_id == candidate.account_id
        row_wallet = row.account_id in wallets and hygiene.TOLL_TAG in (row.tags or [])
        if (
            reads_toll
            and not same_account
            and (
                (
                    candidate_wallet
                    and not row_wallet
                    and hygiene.reads_toll(row.merchant, row.counterparty)
                    # A day apart needs a placed account (a real UPI / bank debit): a
                    # row with none may be an earlier FASTag toll, i.e. a return trip.
                    and (row.occurred_on == candidate.occurred_on or row.account_id is not None)
                )
                or (not candidate_wallet and row_wallet)
            )
        ):
            return MatchResult(
                kind="medium",
                transaction_id=row.id,
                reason="same toll and amount, within a day, on another account; possible duplicate",
            )
        if reads_bill and (
            hygiene.reads_card_bill(row.merchant, row.counterparty)
            or "credit-card" in (row.tags or [])
        ):
            return MatchResult(
                kind="medium",
                transaction_id=row.id,
                reason="same card bill amount, within a day; possible duplicate",
            )
    return MatchResult(kind="none")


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
    parsed: ParsedCandidate | None = None,
    review_question: str | None = None,
    review_options: list[dict] | None = None,
) -> FinanceTransaction:
    """Write the canonical row through the one finance service.

    A source-supplied review option that the service allowlist rejects is
    dropped (the row still books with its question) rather than losing the row.
    """
    data = {
        "occurred_on": candidate.occurred_on,
        "amount_minor": candidate.amount_minor,
        "my_share_minor": candidate.amount_minor,
        "direction": direction,
        "head_id": head_id,
        "account_id": candidate.account_id,
        # The row's merchant is the source's merchant; the candidate's matching
        # key falls back to the payee, which is not a merchant name.
        "merchant": parsed.merchant if parsed is not None else candidate.merchant,
        "source": source.source,
        "status": status,
        "external_ref": source.external_message_id,
    }
    if parsed is not None:
        data.update(
            {
                "title": parsed.title,
                "tags": list(parsed.tags),
                "counterparty": parsed.counterparty,
                "place": parsed.place,
            }
        )
        if parsed.one_off and direction == "expense":
            data["one_off"] = True
        if parsed.cashback and direction == "refund":
            # Card value, not money back from a merchant: it lowers total Spent
            # but belongs to no Head (even one the model or a rule suggested).
            data["cashback"] = True
            data["head_id"] = None
    if status == "needs_review":
        data["review_question"] = review_question
        data["review_options"] = review_options or []
    try:
        return await finance_service.create_transaction(db, user_id, data)
    except ValueError:
        if not data.get("review_options"):
            raise
        await _assert_ref_free(db, user_id, source)
        data["review_options"] = []
        return await finance_service.create_transaction(db, user_id, data)


async def _assert_ref_free(db: AsyncSession, user_id: str, source: FinanceSourceRecord) -> None:
    """Re-raise the idempotency collision instead of retrying without options."""
    if await _transaction_by_external_ref(db, user_id, source.source, source.external_message_id):
        raise ValueError("That source message is already recorded.")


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


async def ingest_parsed(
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

    The caller has already parsed the evidence; ``None`` means evidence-only
    (still stored for audit and later re-parsing).

    ``imported_history`` marks a one-time history import. It does **not** weaken
    the gate: an imported item auto-books exactly when a live capture would
    (trusted source, amount, account/card identity, non-medium
    dedupe) and only gains provenance in the note when it stages for review.
    """
    existing = await _find_source_record(db, user_id, source_name, external_message_id)
    if existing is not None:
        candidate = await candidate_for_source(db, user_id, existing.id)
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
        parsed_at=utcnow() if parsed is not None else None,
    )
    db.add(source)
    await db.flush()

    if parsed is None:
        # Not a recognised transaction template. The evidence is kept so a
        # later parser version can re-read it; nothing enters the review queue.
        source.parse_note = "No parser matched this message."
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id, status="parse_failed", note=source.parse_note
        )
    return await book_parsed(db, user_id, source, parsed, imported_history=imported_history)


async def book_parsed(
    db: AsyncSession,
    user_id: str,
    source: FinanceSourceRecord,
    parsed: ParsedCandidate,
    *,
    imported_history: bool = False,
) -> IngestOutcome:
    """Book, merge or stage one candidate against already-stored evidence.

    Exactly one candidate per source record (the unique constraint is the
    idempotency key); callers make sure the record has none yet.
    """
    if parsed.kind not in BOOKABLE_KINDS and parsed.kind != "unknown":
        # OTP / promo / payment request / failed / declined: evidence only.
        source.parse_note = parsed.note or parsed.kind
        await db.flush()
        return IngestOutcome(source_record_id=source.id, status="ignored", note=source.parse_note)

    tz = await user_tz(db, user_id)
    occurred_on = parsed.occurred_on
    if occurred_on is None:
        received_at = source.received_at or utcnow()
        occurred_on = received_at.replace(tzinfo=UTC).astimezone(tz).date()

    account = await _resolve_account(db, user_id, parsed)
    suggested_head = await _suggested_head(db, user_id, parsed)
    candidate = FinanceCaptureCandidate(
        user_id=user_id,
        source=source.source,
        source_record_id=source.id,
        status=STAGED,
        kind=parsed.kind if parsed.kind in CANDIDATE_KINDS else "unknown",
        trusted=parsed.trusted,
        amount_minor=parsed.amount_minor,
        direction=parsed.kind if parsed.kind in BOOKABLE_KINDS else None,
        merchant=parsed.merchant or parsed.counterparty,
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
        return await _stage(
            db,
            user_id,
            candidate,
            source,
            parsed,
            reason=parsed.stage_reason or REASON_TYPE_UNCLEAR,
            imported_history=imported_history,
        )

    match = await _find_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=candidate.id,
    )
    if match.kind == "strong":
        candidate.status = MERGED
        candidate.transaction_id = match.transaction_id
        candidate.note = match.reason or "Matched an existing expense"
        candidate.reviewed_at = utcnow()
        if match.reason == amazon_pay.FOLD_REASON and candidate.account_id:
            await amazon_pay.fold(db, user_id, match.transaction_id or "", candidate.account_id)
        write_effect(EffectResource.finance)
        await db.flush()
        return IngestOutcome(
            source_record_id=source.id,
            status=MERGED,
            candidate_id=candidate.id,
            transaction_id=match.transaction_id,
            note=candidate.note,
        )

    reason: str | None = None
    if match.kind == "medium":
        reason = REASON_DUPLICATE
        candidate.note = (
            "Possible duplicate — review before booking."
            if not candidate.note
            else f"{candidate.note} Possible duplicate."
        )
    elif parsed.amount_minor is None:
        reason = REASON_NO_AMOUNT
    elif not parsed.trusted:
        reason = REASON_UNTRUSTED
    elif parsed.stage_reason:
        reason = parsed.stage_reason
    elif parsed.account_last4 is None and parsed.account_id is None:
        reason = REASON_NO_ACCOUNT
    if reason is not None:
        if candidate.note is None and reason in (REASON_NO_AMOUNT, REASON_NO_ACCOUNT):
            candidate.note = (
                "Missing account/card identity or amount."
                if parsed.amount_minor is not None
                else "Missing amount."
            )
        return await _stage(
            db,
            user_id,
            candidate,
            source,
            parsed,
            reason=reason,
            imported_history=imported_history,
            match_id=match.transaction_id if match.kind == "medium" else None,
        )

    try:
        transaction = await _create_from_candidate(
            db,
            user_id,
            candidate,
            source,
            head_id=candidate.suggested_head_id,
            direction=candidate.direction or "expense",
            parsed=parsed,
        )
    except ValueError:
        # The idempotency key fired (a concurrent/replayed pass booked it first).
        return await _merge_into_existing_ref(db, user_id, candidate, source)

    candidate.status = AUTO_POSTED
    candidate.transaction_id = transaction.id
    candidate.reviewed_at = utcnow()
    await db.flush()
    return IngestOutcome(
        source_record_id=source.id,
        status=AUTO_POSTED,
        candidate_id=candidate.id,
        transaction_id=transaction.id,
    )


async def _merge_into_existing_ref(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    source: FinanceSourceRecord,
) -> IngestOutcome:
    transaction = await _transaction_by_external_ref(
        db, user_id, source.source, source.external_message_id
    )
    if transaction is None:
        raise ValueError("Could not book or find this capture.")
    candidate.status = MERGED
    candidate.transaction_id = transaction.id
    candidate.reviewed_at = utcnow()
    await db.flush()
    return IngestOutcome(
        source_record_id=source.id,
        status=MERGED,
        candidate_id=candidate.id,
        transaction_id=transaction.id,
    )


async def _stage(
    db: AsyncSession,
    user_id: str,
    candidate: FinanceCaptureCandidate,
    source: FinanceSourceRecord,
    parsed: ParsedCandidate,
    *,
    reason: str,
    imported_history: bool,
    match_id: str | None = None,
) -> IngestOutcome:
    """Stage a candidate: with a proven amount it becomes a ``needs_review`` row.

    The row asks one question (the source's, unless the reason is a possible
    duplicate the source could not know about; else a deterministic one) and
    counts nowhere until the owner answers. Without an amount there is nothing
    to ask about, so only the candidate is kept.
    """
    if imported_history:
        candidate.note = (
            IMPORT_REVIEW_NOTE if not candidate.note else f"{IMPORT_REVIEW_NOTE} {candidate.note}"
        )
    reasons = [reason, *(r for r in parsed.stage_reasons if r != reason)]
    if REASON_NEW_ACCOUNT in reasons:
        # The account question goes first: one answer posts every row that
        # waited only on it, and the rest then ask their own question.
        reasons.remove(REASON_NEW_ACCOUNT)
        reasons.insert(0, REASON_NEW_ACCOUNT)
    first = reasons[0]
    candidate.review_reasons = reasons
    transaction_id: str | None = None
    if candidate.amount_minor is not None:
        direction = candidate.direction or "expense"
        question, options = review_prompt(
            first,
            amount_minor=candidate.amount_minor,
            payee=parsed.merchant or parsed.counterparty,
            direction=direction,
            day=candidate.occurred_on,
            accounts=(
                await answer_accounts(
                    db,
                    user_id,
                    parsed.account_kind,
                    parsed.account_institution,
                    parsed.account_tail,
                )
                if first == REASON_NO_ACCOUNT
                else None
            ),
        )
        if first == REASON_DUPLICATE and match_id:
            question = await duplicate_question(
                db,
                user_id,
                question,
                this=facts_of_candidate(candidate, parsed, parsed.merchant or parsed.counterparty),
                earlier=match_id,
            )
        if parsed.review_question and first == parsed.stage_reason:
            # The source's own deterministic question (the account, own money).
            question = parsed.review_question
            options = list(parsed.review_options) or options
        elif parsed.review_options and first in TYPE_REASONS:
            options = with_model_options(options, parsed.review_options)
        try:
            row = await _create_from_candidate(
                db,
                user_id,
                candidate,
                source,
                head_id=candidate.suggested_head_id,
                direction=direction,
                status="needs_review",
                parsed=parsed,
                review_question=question,
                review_options=options,
            )
        except ValueError:
            return await _merge_into_existing_ref(db, user_id, candidate, source)
        transaction_id = row.id
        candidate.transaction_id = row.id
    write_effect(EffectResource.finance)
    await db.flush()
    return IngestOutcome(
        source_record_id=source.id,
        status=STAGED,
        candidate_id=candidate.id,
        transaction_id=transaction_id,
        note=candidate.note,
    )


# --- Human decisions ----------------------------------------------------------


_ACCEPT_DIRECTIONS = ("expense", "refund", "income", "transfer", "investment")


async def _staged_row(
    db: AsyncSession, user_id: str, candidate: FinanceCaptureCandidate
) -> FinanceTransaction | None:
    """The ledger row a staged candidate put in the feed (live), if any."""
    if not candidate.transaction_id:
        return None
    return await finance_service.get_transaction(db, user_id, candidate.transaction_id)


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
    row (its own staged row is removed) instead of booking a duplicate. Otherwise
    the staged ``needs_review`` row is posted (or, for a candidate staged without
    one, a row is created). The write materialises through the one finance
    service, so it is a normal audited Expense; the review accept itself is a
    REST decision, not a trust-spine UndoSpec write.
    """
    candidate = await get_candidate(db, user_id, candidate_id)
    if candidate is None:
        raise ValueError("Capture candidate not found.")
    if candidate.status == CHOSEN and candidate.transaction_id:
        transaction = await finance_service.get_transaction(db, user_id, candidate.transaction_id)
        if transaction is None or (head_id is None and head_name is None and direction is None):
            return candidate, transaction
        # Answered inline (posting the row closed its candidate): the overrides still apply.
    elif candidate.status != STAGED:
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

    staged_row = await _staged_row(db, user_id, candidate)
    if candidate.transaction_id and staged_row is None:
        # The owner already removed its row from the feed: nothing to accept,
        # and the candidate stays staged rather than claiming an approval.
        raise ValueError("Capture candidate not found.")
    # A "possible duplicate" staged earlier may now have a strong match. Merge
    # rather than book a second expense for the same real payment.
    resolved_direction = direction or candidate.direction or "expense"
    match = await _find_match(
        db,
        user_id,
        candidate,
        exclude_candidate_id=candidate.id,
        exclude_transaction_id=candidate.transaction_id,
        direction=resolved_direction,
    )
    if (
        match.kind == "strong"
        and match.transaction_id
        and (staged_row is None or staged_row.status == "needs_review")
    ):
        existing = await finance_service.get_transaction(db, user_id, match.transaction_id)
        if existing is not None:
            if staged_row is not None:
                await finance_service.soft_delete_transaction(db, staged_row)
            if match.reason == amazon_pay.FOLD_REASON and candidate.account_id:
                await amazon_pay.fold(db, user_id, existing.id, candidate.account_id)
            candidate.status = MERGED
            candidate.transaction_id = existing.id
            candidate.note = "Accepted as the existing expense (strong match)."
            candidate.reviewed_at = utcnow()
            write_effect(EffectResource.finance)
            await db.flush()
            return candidate, existing

    if staged_row is not None:
        # Posts a row still waiting, or applies the overrides to one the owner
        # already answered inline; either way the accept's choices are kept. A
        # family row (booked at its plain type, then retyped) stays family
        # unless the accept names a type.
        accepted_direction = (
            FAMILY if direction is None and staged_row.direction == FAMILY else resolved_direction
        )
        transaction = await finance_service.update_transaction(
            db,
            user_id,
            staged_row,
            {"status": "posted", "direction": accepted_direction, "head_id": resolved_head_id},
        )
    else:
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
    candidate.reviewed_at = utcnow()
    write_effect(EffectResource.finance)
    await db.flush()
    return candidate, transaction


async def ignore_candidate(
    db: AsyncSession, user_id: str, candidate_id: str
) -> FinanceCaptureCandidate:
    """Ignore a staged candidate; its ``needs_review`` row leaves the feed (soft)."""
    candidate = await get_candidate(db, user_id, candidate_id)
    if candidate is None:
        raise ValueError("Capture candidate not found.")
    if candidate.status == IGNORED:
        return candidate
    if candidate.status != STAGED:
        raise ValueError(f"Candidate is already {candidate.status}.")
    staged_row = await _staged_row(db, user_id, candidate)
    if staged_row is not None and staged_row.status == "needs_review":
        await finance_service.soft_delete_transaction(db, staged_row)
    candidate.status = IGNORED
    candidate.ignored_at = utcnow()
    candidate.reviewed_at = utcnow()
    write_effect(EffectResource.finance)
    await db.flush()
    return candidate
