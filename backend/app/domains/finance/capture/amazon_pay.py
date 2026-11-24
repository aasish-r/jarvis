"""Amazon Pay: a wallet that signs its own mail, and one row per real payment (#544).

The Amazon Pay balance is a ``wallet`` account (``wallets.py``), like a FASTag. Its
own mail (DKIM ``amazonpay.in``, ``trust.wallet_signer``) is read by the normal pass:
``verify.assess`` proves a "payment … successful" mail as a debit on the wallet and a
"refund / cashback … to your Amazon Pay balance" mail as a credit on it, and the
processor books it through the shared core on the owner's **Amazon Pay** wallet,
created on first use with no question (``accounts.discover_account``). The mail can
book on that wallet only, never on a bank or card account.

A payment made *through* Amazon Pay with a card or UPI is reported twice: by
Amazon's mail and by the bank or card alert. Both arrive in either order, so the
matcher pairs them (:func:`find_pair`, called by ``pipeline._find_related_repeat``):
the same amount, as spending, within ``pipeline.PAIR_WINDOW_DAYS``, one side on the
Amazon Pay wallet and the other on a bank or card account.

* **Strong**: the bank or card side names Amazon Pay, or both name the same merchant
  (a shared distinctive word: "IRCTC APP." and "IRCTC WEB"). One row, on the bank or
  card account, with the Amazon mail as its evidence: an Amazon mail arriving second
  merges into the bank row; a bank alert arriving second folds the wallet row onto
  its account (:func:`fold`; the wallet row must be posted and the account
  confirmed, else the owner is asked).
* **Medium**: the same amount with nothing that tells the two apart: the newer row
  asks the existing "same payment?" question (``possible_duplicate``). Only when one
  side names no payee of its own (blank, a code, or only a gateway such as Amazon or
  PayU): two sides that each name a different payee ("irctc" and "MAX HEALTHCARE
  INST") are two payments and never ask (:func:`tells_apart`).

The wallet row booked because no charge matched says so in its evidence summary
(:data:`UNMATCHED_SUMMARY`); once a charge folds in, it reads as a plain Amazon Pay
payment. Capture never writes the wallet's balance (``wallets.py`` derives it).
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture.accounts import at_institution, institution_key
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.capture.trust import WALLET_DKIM_DOMAINS, WALLET_INSTITUTIONS
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.money import format_inr

WALLET = "Amazon Pay"
UNMATCHED_SUMMARY = "From your Amazon Pay balance — no bank or card charge matched this payment."
STRONG_REASON = "same Amazon Pay payment, reported by the bank or card"
FOLD_REASON = "the bank or card charge of an Amazon Pay payment"
MEDIUM_REASON = "same amount as an Amazon Pay payment, within a day; possible duplicate"

_CHARGE_KINDS = ("bank", "credit_card")
_NAMES_WALLET_RE = re.compile(r"amazon\s*pay|\bamzn\s*pay\b|\bapay\b", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z][a-z0-9]{3,}")
# Names a charge may carry for any payment it routes: never proof of another payee.
_GATEWAY_WORDS = frozenset(
    {"amazon", "amzn", "payu", "razorpay", "billdesk", "ccavenue", "cashfree", "juspay"}
)
# Words that say nothing about who was paid.
_PLAIN_WORDS = frozenset(
    {
        "india",
        "private",
        "limited",
        "payment",
        "payments",
        "online",
        "services",
        "service",
        "store",
        "stores",
        "retail",
        "technologies",
        "merchant",
        "upi",
        "transaction",
        "purchase",
        "order",
        "ticket",
        "tickets",
        "with",
        "from",
    }
)


def names_wallet(*texts: str | None) -> bool:
    """Any of the texts names Amazon Pay ("AMAZON PAY INDIA", "amazonpay@apl")."""
    return any(_NAMES_WALLET_RE.search(text or "") for text in texts)


def _words(*texts: str | None) -> set[str]:
    found: set[str] = set()
    for text in texts:
        found.update(_WORD_RE.findall((text or "").lower()))
    return found - _PLAIN_WORDS


def same_merchant(mine: list[str | None], theirs: list[str | None]) -> bool:
    """Both sides name the same payee: a distinctive word in common."""
    return bool(_words(*mine) & _words(*theirs))


def _payee_names(*texts: str | None) -> set[str]:
    """The words that name who was paid; none when the text names only a gateway."""
    names = {word for word in _words(*texts) if word.isalpha()}
    return set() if names & _GATEWAY_WORDS else names


def tells_apart(mine: list[str | None], theirs: list[str | None]) -> bool:
    """Both sides name their payee, and by different names: two payments, not one
    reported twice. A side with no payee name of its own could be either."""
    a, b = _payee_names(*mine), _payee_names(*theirs)
    return bool(a) and bool(b) and not (a & b)


def summary(*, direction: str | None, amount_minor: int | None, merchant: str | None) -> str:
    """The evidence line for a matched Amazon Pay mail: "Amazon Pay payment · ₹488.31 · IRCTC"."""
    label = "refund" if direction == "credit" else "payment"
    parts = [f"{WALLET} {label}"]
    if amount_minor:
        parts.append(format_inr(amount_minor))
    if merchant and merchant.strip():
        parts.append(merchant.strip()[:80])
    return " · ".join(parts)[:255]


async def wallet_ids(db: AsyncSession, user_id: str) -> set[str]:
    """The owner's Amazon Pay wallet accounts (archived too: their rows still pair)."""
    result = await db.execute(
        select(FinanceAccount).where(
            FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet"
        )
    )
    return {
        account.id
        for account in result.scalars().all()
        if any(
            at_institution(account, name)
            or (not account.institution and institution_key(account.name) == institution_key(name))
            for name in WALLET_INSTITUTIONS
        )
    }


async def _carries_wallet_mail(db: AsyncSession, user_id: str, transaction_id: str) -> bool:
    """The row already has a wallet's own mail as evidence (it paired once already)."""
    found = await db.execute(
        select(FinanceSourceRecord.id)
        .join(
            FinanceCaptureCandidate,
            FinanceCaptureCandidate.source_record_id == FinanceSourceRecord.id,
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == transaction_id,
            or_(
                FinanceSourceRecord.dkim_domain.in_(list(WALLET_DKIM_DOMAINS)),
                *(FinanceSourceRecord.dkim_domain.like(f"%.{d}") for d in WALLET_DKIM_DOMAINS),
            ),
        )
        .limit(1)
    )
    return found.first() is not None


def _payees(row: FinanceTransaction) -> list[str | None]:
    return [row.merchant, row.counterparty]


async def find_pair(
    db: AsyncSession,
    user_id: str,
    *,
    amount_minor: int,
    occurred_on: date,
    account_id: str | None,
    names: list[str | None],
    window_days: int,
    exclude_transaction_id: str | None,
) -> tuple[str, str, str] | None:
    """``(kind, transaction_id, reason)`` when this spend pairs with the other side.

    ``kind`` is ``strong`` (an Amazon mail joins the bank or card row), ``fold`` (a
    bank or card charge takes over the wallet row) or ``medium`` (asked, only when
    nothing tells the two apart: :func:`tells_apart`). ``None`` when this candidate
    is on neither side or nothing pairs.
    """
    if account_id is None:
        return None
    wallets = await wallet_ids(db, user_id)
    if not wallets:
        return None
    on_wallet = account_id in wallets
    if not on_wallet:
        account = await db.get(FinanceAccount, account_id)
        if account is None or account.user_id != user_id or account.kind not in _CHARGE_KINDS:
            return None
    else:
        account = None
    statement = (
        select(FinanceTransaction)
        .join(FinanceAccount, FinanceAccount.id == FinanceTransaction.account_id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.direction == "expense",
            FinanceTransaction.amount_minor == amount_minor,
            FinanceTransaction.occurred_on >= occurred_on - timedelta(days=window_days),
            FinanceTransaction.occurred_on <= occurred_on + timedelta(days=window_days),
        )
    )
    if on_wallet:
        statement = statement.where(FinanceAccount.kind.in_(_CHARGE_KINDS))
    else:
        statement = statement.where(FinanceTransaction.account_id.in_(wallets))
    if exclude_transaction_id:
        statement = statement.where(FinanceTransaction.id != exclude_transaction_id)
    rows = list((await db.execute(statement.order_by(FinanceTransaction.created_at))).scalars())
    medium: FinanceTransaction | None = None
    for row in rows:
        if on_wallet:
            if await _carries_wallet_mail(db, user_id, row.id):
                continue  # that charge already has its Amazon mail: this is another payment
            # The Amazon mail: the bank or card side must name Amazon Pay or the merchant.
            named = names_wallet(*_payees(row), row.title) or same_merchant(names, _payees(row))
            if named:
                return "strong", row.id, STRONG_REASON
        else:
            named = names_wallet(*names) or same_merchant(names, _payees(row))
            if named and row.status == "posted" and account is not None and not account.discovered:
                return "fold", row.id, FOLD_REASON
        if not named and tells_apart(names, _payees(row)):
            continue  # each names a different payee: another payment of the same amount
        medium = medium or row
    if medium is not None:
        return "medium", medium.id, MEDIUM_REASON
    return None


async def fold(db: AsyncSession, user_id: str, transaction_id: str, account_id: str) -> None:
    """The bank or card charge of a wallet row arrived: the row moves to its account.

    One row stays (Spent counts it once), the Amazon mail stays its evidence, and its
    summary no longer says no charge matched.
    """
    row = await finance_service.get_transaction(db, user_id, transaction_id)
    if row is None or row.account_id == account_id:
        return
    await finance_service.update_transaction(
        db, user_id, row, {"account_id": account_id}, owner_edit=False
    )
    records = await db.execute(
        select(FinanceSourceRecord)
        .join(
            FinanceCaptureCandidate,
            FinanceCaptureCandidate.source_record_id == FinanceSourceRecord.id,
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == row.id,
            FinanceSourceRecord.summary == UNMATCHED_SUMMARY,
        )
    )
    for record in records.scalars().all():
        record.summary = summary(
            direction="debit", amount_minor=row.amount_minor, merchant=row.merchant
        )
    await db.flush()
