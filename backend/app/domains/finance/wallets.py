"""Wallets: prepaid balances the owner spends from (#544).

A ``wallet`` account is any stored-value balance: a FASTag (#354), the Amazon Pay
balance, a Paytm wallet. Spending from it is an Expense on that account, a top-up
from a bank or card is a Transfer into it (``counter_account_id``), and a refund or
cashback into it is a refund on it. A wallet never counts in Available or money on
hand (those sum bank and credit-card accounts only).

**The balance rule (one rule, derived on read).** A wallet's balance is known
only once it has been *stated*: the owner types it (an account PATCH stamps
``balance_as_of`` now), or the issuer's own FASTag alert prints it ("Available
balance: ₹ 572.00"; ``capture.accounts.update_balance`` stamps the moment that
mail arrived). Until then ``balance_minor`` is ``None`` and the Money page offers
"Set balance" instead of inventing a number. Once stated,

    balance = the stated ``balance_minor`` + Σ movement of each counted row

where a row is *counted* when it is live (not deleted, not ``needs_review``) and
came after the statement: dated after the statement's owner-local day, or dated
that same day with its own moment after the statement. A row's moment is when
the mail that booked it arrived (``FinanceSourceRecord.received_at``, the
earliest when several did), else when it was created. So the toll an alert's
balance is printed under is already in that balance (as is a payment the owner
had booked when they typed one), and a row that arrives later that day moves it,
whatever order the mail is read in. This mirrors the loan rule
(``own_money.outstanding_after``): a row dated before the day the balance was
stated is already in it, so a re-read of old mail never moves the balance.
Because the rows are summed on every read, editing, deleting or restoring a row
moves the balance with no bookkeeping, and nothing is ever applied twice.

Movement of a row, by its total paid (``amount_minor``, not My share: the whole
payment left the wallet):

* on the wallet (``account_id``): ``expense`` / ``transfer`` / ``investment`` /
  family ``out`` lower it; ``refund`` / ``income`` / family ``in`` raise it;
* into the wallet (``counter_account_id``, from another account): raises it.

Every surface that shows a wallet's balance reads it from here (the wallets read,
the accounts list, ``finance.summary``), so a re-typed balance always starts from
the number the owner was shown.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today as local_today
from app.core.time import user_tz
from app.domains.finance import windows
from app.domains.finance.capture.models import FinanceCaptureCandidate, FinanceSourceRecord
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.money import format_inr
from app.domains.finance.schemas import WalletResponse, WalletsResponse

WALLET_KIND = "wallet"

_LOWERS = frozenset({"expense", "transfer", "investment"})
_RAISES = frozenset({"refund", "income"})


def movement(row: FinanceTransaction, wallet_id: str) -> int:
    """What one row does to the wallet's balance, in paise (pure)."""
    amount = int(row.amount_minor or 0)
    if row.account_id == wallet_id:
        if row.direction in _LOWERS:
            return -amount
        if row.direction in _RAISES:
            return amount
        if row.direction == "family":
            return amount if row.flow == "in" else -amount
        return 0
    if row.counter_account_id == wallet_id and row.direction == "transfer":
        return amount
    return 0


def _as_utc_naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def counts_after(
    row: FinanceTransaction,
    stated_at: datetime,
    stated_day: date,
    moment: datetime | None = None,
) -> bool:
    """True when the row came after the balance was stated (pure; see the module rule).

    ``stated_at`` is the statement's UTC moment and ``stated_day`` its owner-local day;
    ``moment`` is when the row's own mail arrived (``None``: a row no mail booked,
    whose moment is its creation).
    """
    if row.occurred_on > stated_day:
        return True
    if row.occurred_on < stated_day:
        return False
    moment = moment or row.created_at
    # ``created_at`` is stored to the second (the database clock): compare at that grain.
    stated = _as_utc_naive(stated_at).replace(microsecond=0)
    return moment is not None and _as_utc_naive(moment).replace(microsecond=0) > stated


def _local_day(moment: datetime, tz) -> date:
    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(tz).date()


async def _live_rows(
    db: AsyncSession, user_id: str, wallet_ids: list[str]
) -> list[FinanceTransaction]:
    if not wallet_ids:
        return []
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.status != "needs_review",
            or_(
                FinanceTransaction.account_id.in_(wallet_ids),
                FinanceTransaction.counter_account_id.in_(wallet_ids),
            ),
        )
    )
    return list(result.scalars().all())


async def _mail_moments(
    db: AsyncSession, user_id: str, rows: list[FinanceTransaction]
) -> dict[str, datetime]:
    """When the mail that booked each row arrived (the earliest of several)."""
    if not rows:
        return {}
    candidate, record = FinanceCaptureCandidate, FinanceSourceRecord
    result = await db.execute(
        select(candidate.transaction_id, func.min(record.received_at))
        .join(record, record.id == candidate.source_record_id)
        .where(
            candidate.user_id == user_id,
            candidate.transaction_id.in_([row.id for row in rows]),
            record.received_at.is_not(None),
        )
        .group_by(candidate.transaction_id)
    )
    return {transaction_id: received for transaction_id, received in result.all()}


async def current_balances(
    db: AsyncSession, user_id: str, accounts: Iterable[FinanceAccount]
) -> dict[str, int | None]:
    """Each wallet's balance now (``None`` until one is stated); other kinds are skipped."""
    wallets = [account for account in accounts if account.kind == WALLET_KIND]
    if not wallets:
        return {}
    tz = await user_tz(db, user_id)
    rows = await _live_rows(db, user_id, [wallet.id for wallet in wallets])
    moments = await _mail_moments(db, user_id, rows)
    balances: dict[str, int | None] = {}
    for wallet in wallets:
        if wallet.balance_as_of is None:
            balances[wallet.id] = None
            continue
        stated_day = _local_day(wallet.balance_as_of, tz)
        balances[wallet.id] = int(wallet.balance_minor or 0) + sum(
            movement(row, wallet.id)
            for row in rows
            if counts_after(row, wallet.balance_as_of, stated_day, moments.get(row.id))
        )
    return balances


def _net_spend(row: FinanceTransaction) -> int:
    share = int(row.my_share_minor or 0)
    if row.direction == "expense":
        return share
    if row.direction == "refund":
        return -share
    return 0


async def wallets_response(
    db: AsyncSession, user_id: str, *, as_of: date | None = None
) -> WalletsResponse:
    """Every live wallet, oldest first, with its balance now and a month's spend.

    The spend is the same net My share Spent counts (expenses minus refunds,
    waiting rows excluded) for rows on the wallet in the owner-local month
    containing ``as_of`` (default: today), so it can be negative in a month of
    cashback with no spending.
    """
    accounts = list(
        (
            await db.execute(
                select(FinanceAccount)
                .where(
                    FinanceAccount.user_id == user_id,
                    FinanceAccount.kind == WALLET_KIND,
                    FinanceAccount.is_archived.is_(False),
                )
                .order_by(FinanceAccount.created_at, FinanceAccount.id)
            )
        )
        .scalars()
        .all()
    )
    if not accounts:
        return WalletsResponse()
    balances = await current_balances(db, user_id, accounts)
    day = as_of or await local_today(db, user_id)
    start, end = windows.month_start(day), windows.month_end_exclusive(day)
    rows = await _live_rows(db, user_id, [account.id for account in accounts])
    wallets: list[WalletResponse] = []
    for account in accounts:
        spent = sum(
            _net_spend(row)
            for row in rows
            if row.account_id == account.id and start <= row.occurred_on < end
        )
        wallets.append(
            WalletResponse(
                account_id=account.id,
                name=account.name,
                institution=account.institution,
                last4=account.last4,
                balance_minor=balances.get(account.id),
                balance_as_of=account.balance_as_of,
                spent_this_month_minor=spent,
                discovered=bool(account.discovered),
            )
        )
    known = [w.balance_minor for w in wallets if w.balance_minor is not None]
    return WalletsResponse(
        wallets=wallets,
        total_balance_minor=sum(known) if known else None,
        spent_this_month_minor=sum(w.spent_this_month_minor for w in wallets),
    )


def spend_phrase(minor: int, when: str = "this month") -> str:
    """ "₹488.31 spent this month", or "₹50 back this month" when refunds and cashback
    outweighed spending (never a negative "spent")."""
    if minor < 0:
        return f"{format_inr(-minor)} back {when}"
    return f"{format_inr(minor)} spent {when}"


def wallet_label(wallet: WalletResponse, when: str = "this month") -> str:
    """One line for the Assistant, e.g. "Amazon Pay: ₹1,240 now · ₹488.31 spent this month"
    or "FASTag ••5569 (not confirmed yet): balance not set · ₹125 spent this month"."""
    name = wallet.name
    if wallet.last4 and wallet.last4 not in name:
        name = f"{name} ••{wallet.last4}"
    if wallet.discovered:
        name = f"{name} (not confirmed yet)"
    balance = (
        f"{format_inr(wallet.balance_minor)} now"
        if wallet.balance_minor is not None
        else "balance not set"
    )
    return f"{name}: {balance} · {spend_phrase(wallet.spent_this_month_minor, when)}"


def wallets_summary(wallets: WalletsResponse, when: str = "this month") -> list[str]:
    """The Assistant's lines for ``finance.summary``: one per wallet, none when no wallet."""
    return [wallet_label(wallet, when) for wallet in wallets.wallets]
