"""Investment confirmations pair with the bank debit that funded them (#354).

A platform's confirmation (a SIP, a broker top-up) proves *what* a debit was,
never that money moved: it books only by pairing with a captured bank debit of
the same amount within :data:`PAIR_DAYS` that **reads as investing** — typed
investment, or paid to the platform or a clearing house (whole-word match on a
name of at least three characters). Equal amounts alone never turn a restaurant
bill into an investment, and a debit already paired with a confirmation is not
paired again.

Either order works:

* **debit first** — the confirmation retypes the debit to ``investment`` (with
  the platform as counterparty) and attaches as its evidence;
* **confirmation first** — it stages as a ``needs_review`` investment, and the
  later debit fills in its account and attaches as evidence.

Pairing posts a waiting row only when every reason it waited for is one a
confirmation answers (``verify.TYPE_ONLY_REASONS``: the type). A possible
duplicate, a not-yet-confirmed account or an unanchored amount keeps it waiting.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline, verify
from app.domains.finance.capture.candidate import ParsedCandidate, normalize_merchant
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.models import FinanceAccount, FinanceTransaction

PAIR_DAYS = 3
MIN_PLATFORM_CHARS = 3
# The one investment-platform allowlist (#355): (display name, payee phrases).
# A phrase matches whole words of the normalised payee ("NACH-DR NEXTBILLION
# TECHNOLOGY GROWW" is Groww; "GROWWELL TRADERS" is not). A ``None`` display is a
# generic investing phrase: the row keeps its payee as written.
INVESTMENT_PLATFORMS: tuple[tuple[str | None, tuple[str, ...]], ...] = (
    ("Zerodha", ("zerodha", "coin by zerodha")),
    ("Groww", ("groww", "nextbillion")),
    ("Vested", ("vested", "vested finance", "vestedfinance")),
    ("INDmoney", ("indmoney", "ind money")),
    ("CoinDCX", ("coindcx", "neblio technologies")),
    ("Upstox", ("upstox", "rksv")),
    ("Kuvera", ("kuvera",)),
    ("Paytm Money", ("paytm money", "paytmmoney")),
    ("Angel One", ("angel one", "angelone", "angel broking")),
    ("Dhan", ("dhan securities", "raise securities", "moneylicious")),
    ("ICCL", ("iccl", "indian clearing", "clearing corp")),
    ("NSE Clearing", ("nse clearing", "nsccl")),
    ("BSE StAR MF", ("bse star", "star mf", "bsestarmf", "bse ltd", "bse limited")),
    ("CAMS", ("cams", "computer age management")),
    ("KFintech", ("kfintech", "kfin", "karvy")),
    ("PPF", ("ppf", "public provident fund")),
    ("NPS", ("nps", "nps trust", "protean", "nsdl cra", "national pension")),
    (
        "Fixed deposit",
        ("fixed deposit", "fd booked", "fd booking", "trf to fd", "transfer to fd", "term deposit"),
    ),
    (None, ("mutual fund",)),
)
# Names too common to match inside a longer payee ("Dhan Laxmi Stores"): only
# when they are the whole payee.
EXACT_PLATFORMS: dict[str, str] = {"dhan": "Dhan", "fd": "Fixed deposit"}
# "SIP" names an investment only beside a mandate/fund word ("ACH D- SIP HDFC
# MF"), never on its own (a café called "Sip N Bite").
_SIP_CONTEXT = frozenset(
    {"ach", "nach", "mandate", "mf", "fund", "funds", "instalment", "installment", "amc"}
)
_MANDATE_WORDS = frozenset({"ach", "nach", "mandate", "sip"})


def _has_word(haystack: str, needle: str) -> bool:
    return bool(needle) and re.search(rf"\b{re.escape(needle)}\b", haystack) is not None


def platform_for(payees: list[str | None]) -> tuple[bool, str | None]:
    """``(matched, display)`` for a payee on the allowlist (display ``None`` keeps it)."""
    for payee in payees:
        lowered = normalize_merchant(payee)
        if not lowered:
            continue
        if lowered in EXACT_PLATFORMS:
            return True, EXACT_PLATFORMS[lowered]
        for display, phrases in INVESTMENT_PLATFORMS:
            if any(_has_word(lowered, phrase) for phrase in phrases):
                return True, display
        if _has_word(lowered, "sip") and _SIP_CONTEXT & set(lowered.split()):
            return True, None
        # A mutual-fund mandate: "NACH HDFC MF", "ACH D- AXIS MF".
        if _has_word(lowered, "mf") and _MANDATE_WORDS & set(lowered.split()):
            return True, None
    return False, None


def reads_as_investing(payees: list[str | None], platform: str | None) -> bool:
    key = normalize_merchant(platform)
    for payee in payees:
        lowered = normalize_merchant(payee)
        if lowered and len(key) >= MIN_PLATFORM_CHARS and _has_word(lowered, key):
            return True
    return platform_for(payees)[0]


def _window(day: date):
    return (
        FinanceTransaction.occurred_on >= day - timedelta(days=PAIR_DAYS),
        FinanceTransaction.occurred_on <= day + timedelta(days=PAIR_DAYS),
    )


async def _already_confirmed(db: AsyncSession, user_id: str, transaction_id: str) -> bool:
    result = await db.execute(
        select(FinanceCaptureCandidate.id)
        .join(
            FinanceSourceRecord, FinanceSourceRecord.id == FinanceCaptureCandidate.source_record_id
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == transaction_id,
            FinanceSourceRecord.kind == "investment_confirmation",
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def open_reasons(db: AsyncSession, user_id: str, transaction_id: str) -> set[str]:
    """Why the row's own capture staged it (empty for a posted or manual row)."""
    result = await db.execute(
        select(FinanceCaptureCandidate.review_reasons)
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == transaction_id,
            FinanceCaptureCandidate.status == pipeline.STAGED,
        )
        .order_by(FinanceCaptureCandidate.created_at)
        .limit(1)
    )
    return set(result.scalar_one_or_none() or [])


async def merge_evidence(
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
        reviewed_at=pipeline.utcnow(),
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


async def pair_confirmation(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    parsed: ParsedCandidate,
    *,
    day: date,
    platform: str | None,
) -> pipeline.IngestOutcome | None:
    """Debit first: retype the captured debit as Invested; ``None`` when unpaired."""
    result = await db.execute(
        select(FinanceTransaction)
        .join(FinanceAccount, FinanceAccount.id == FinanceTransaction.account_id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == record.source,
            FinanceTransaction.amount_minor == parsed.amount_minor,
            FinanceTransaction.direction.in_(pipeline.OUTFLOW),
            FinanceAccount.kind == "bank",
            *_window(day),
        )
        .order_by(FinanceTransaction.occurred_on)
    )
    for debit in result.scalars().all():
        if not (
            debit.direction == "investment"
            or reads_as_investing([debit.counterparty, debit.merchant, debit.title], platform)
        ):
            continue
        if await _already_confirmed(db, user_id, debit.id):
            continue
        if _automated_may_edit(debit):
            update: dict = {"direction": "investment"}
            if platform:
                update["counterparty"] = platform
            if debit.status == "needs_review" and (
                await open_reasons(db, user_id, debit.id) <= verify.TYPE_ONLY_REASONS
            ):
                update["status"] = "posted"  # the confirmation answered its only question
            await finance_service.update_transaction(db, user_id, debit, update, owner_edit=False)
        return await merge_evidence(
            db, user_id, record, parsed, debit, "Investment confirmation for this debit."
        )
    return None


async def complete_staged_investment(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    parsed: ParsedCandidate,
    *,
    account: FinanceAccount,
    day: date,
    payees: list[str | None],
    debit_reasons: set[str],
) -> pipeline.IngestOutcome | None:
    """Confirmation first: the bank debit completes a waiting investment row."""
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.source == record.source,
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.direction == "investment",
            FinanceTransaction.account_id.is_(None),
            FinanceTransaction.user_edited.is_(False),
            FinanceTransaction.amount_minor == parsed.amount_minor,
            *_window(day),
        )
    )
    for staged in result.scalars().all():
        if not reads_as_investing(payees, staged.counterparty):
            continue
        update: dict = {"account_id": account.id, "occurred_on": day, "direction": "investment"}
        if debit_reasons <= verify.TYPE_ONLY_REASONS:
            update["status"] = "posted"  # proven both ways
        await finance_service.update_transaction(db, user_id, staged, update, owner_edit=False)
        return await merge_evidence(
            db, user_id, record, parsed, staged, "Bank debit for an investment confirmation."
        )
    return None
