"""Card bills: each credit card's next bill, derived on read (#558).

A card bill is a Bill on that card (``BillDueResponse`` with ``kind == "card"``):
one amount and one due date, never stored, never typed. This module only reads;
it never writes a ledger row, a statement or a Bill.

**Which cards.** Only live, confirmed ``credit_card`` accounts: an archived card or a
discovered card the owner has not confirmed has no bill (AC10).

**The cycle** (close day + due offset), per card:

- From the card's own ``ok`` statements (``finance_card_statements``): the newest
  one's ``period_end`` is the anchor, the latest day of month among its newest six
  closes is the close day (repeated every month, clamped, so a 28 Feb close never
  drifts a 30th cycle), and ``due_on − period_end`` is the due offset in days.
- With no ``ok`` statement (HDFC's are locked), from the statement **mail dates**:
  the newest ``received_at`` (owner-local day) of the card's statement rows in any
  status (a row with no card yet counts when the card is its issuer's only live,
  confirmed card) closes the day before it arrived; the close day is the most common
  such day among the newest six mails (the later one on a tie). The offset is the issuer's
  usual gap (``due_on − period_end`` of its newest ``ok`` statement on any card),
  else :data:`DEFAULT_DUE_GAP_DAYS`. Such a due date is a guess: ``due_approx``.
- No statement and no mail: no cycle is known and the card has no bill.

Close dates repeat monthly from that anchor. The **last close** is the latest
close strictly before today (a close day's own spends belong to its cycle); the
**next close** is the first one on or after today.

**What counts as a spend on the card** (always ``amount_minor``, the whole charge,
since the card bills all of it): posted, undeleted rows on the card account —
``expense``, ``investment`` and ``family`` sent (``flow == "out"``) add; a
``transfer`` adds only when its email evidence reads as a debit (money out of the
card, e.g. a wallet load): a credit leg is a payment, and a transfer with no
readable evidence (typed by hand, pruned) may be one, so it never raises the bill;
``refund`` rows (cashback included) subtract. Income, family received and waiting
(``needs_review``) rows are left out.

**The bills** (at most two per card):

- **Closed cycle** (last close): when an ``ok`` statement closed within
  :data:`CLOSE_TOLERANCE_DAYS` of it, its ``total_due_minor`` on its ``due_on``
  (AC1). Otherwise (locked or not arrived yet) that cycle's spends minus refunds,
  due on close + offset, always ``due_approx`` (a projected date). State ``due``.
- **Running cycle** (AC2, AC3): spends minus refunds after the last close through
  today; state ``running``, ``closes_on`` = next close, due = next close + offset.
  It rises as alerts book. A cycle with nothing owed (≤ 0) has no bill.

**Paid** (AC4, closed cycle only): payments dated after the close through
``min(today, due + PAYMENT_GRACE_DAYS)`` cover the bill when any one kind of them
reaches its amount — the card's own transfer credit legs (ICICI's "We have received
payment of INR …"), summed; or transfers from another account with
``counter_account_id`` = the card, summed; or a single bank debit (expense or
transfer, posted or waiting) to CRED or a card-bill payee (``hygiene.reads_card_bill``)
of exactly the amount. Each kind is summed alone, so a credit leg and the bank
debit of the same payment never count twice. ``paid_on`` is the day it was covered;
a paid bill is listed, never counted. A closed-cycle bill whose due date passed
with no payment seen is dropped (Bills' rule: overdue counts as paid).

``bills_for`` returns every bill with ``due_on`` from ``today`` through ``through``,
paid ones included, ordered by due date.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_local, user_tz
from app.domains.finance.capture import accounts as capture_accounts
from app.domains.finance.capture.hygiene import reads_card_bill
from app.domains.finance.capture.models import FinanceCardStatement
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.schemas import BillDueResponse
from app.domains.finance.windows import clamp_day

# Days from close to due when the issuer's gap is unknown (no read statement).
DEFAULT_DUE_GAP_DAYS = 20
# Days after the due date a bank/CRED debit may still be the bill's payment.
PAYMENT_GRACE_DAYS = 3
# A statement's period_end may drift from the projected close by a day or two.
CLOSE_TOLERANCE_DAYS = 3


@dataclass(frozen=True)
class Cycle:
    anchor: date  # a known close
    offset_days: int  # due = close + offset
    approx: bool  # from mail dates, not a read statement
    day: int | None = None  # the close day of month, clamped per month; None = anchor's


def card_name(card: FinanceAccount) -> str:
    """The card's display name with its last four ("ICICI Card ••8003")."""
    name = card.name
    if card.last4 and card.last4 not in name:
        name = f"{name} ••{card.last4}"
    return name


def close_on(anchor: date, months: int, day: int | None = None) -> date:
    """The anchor's close moved by whole months on ``day`` (default the anchor's),
    clamped per month, so a clamped anchor (28 Feb for a 30th close) never drifts."""
    index = anchor.month - 1 + months
    return clamp_day(anchor.year + index // 12, index % 12 + 1, day or anchor.day)


def last_and_next_close(
    anchor: date, today: date, day: int | None = None
) -> tuple[date, date, date]:
    """``(close before last, last close < today, next close >= today)``."""
    k = (today.year - anchor.year) * 12 + (today.month - anchor.month) + 1
    while close_on(anchor, k, day) >= today:
        k -= 1
    while close_on(anchor, k + 1, day) < today:
        k += 1
    return close_on(anchor, k - 1, day), close_on(anchor, k, day), close_on(anchor, k + 1, day)


def _close_day(days: list[int]) -> int:
    """The close day of month from several closes: the most common, later on a tie
    (a clamped short-month close, 28 Feb for the 30th, never wins over the 30th)."""
    counts: dict[int, int] = {}
    for day in days:
        counts[day] = counts.get(day, 0) + 1
    return max(counts, key=lambda d: (counts[d], d))


# --- Reads ------------------------------------------------------------------------


async def _cards(db: AsyncSession, user_id: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == "credit_card",
            FinanceAccount.is_archived.is_(False),
            FinanceAccount.discovered.is_(False),
        )
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    return list(result.scalars().all())


async def _statements(db: AsyncSession, user_id: str) -> list[FinanceCardStatement]:
    result = await db.execute(
        select(FinanceCardStatement).where(FinanceCardStatement.user_id == user_id)
    )
    return list(result.scalars().all())


def _ok(statements: Iterable[FinanceCardStatement]) -> list[FinanceCardStatement]:
    """Read statements with a cycle, newest close first."""
    rows = [
        s
        for s in statements
        if s.status == "ok" and s.period_end is not None and s.due_on is not None
    ]
    return sorted(rows, key=lambda s: s.period_end, reverse=True)


def _cycle(
    card: FinanceAccount,
    cards: list[FinanceAccount],
    statements: list[FinanceCardStatement],
    tz,
) -> Cycle | None:
    own_ok = _ok(s for s in statements if s.account_id == card.id)
    if own_ok:
        newest = own_ok[0]
        return Cycle(
            newest.period_end,
            (newest.due_on - newest.period_end).days,
            approx=False,
            day=max(s.period_end.day for s in own_ok[:6]),
        )

    at_issuer = [c for c in cards if capture_accounts.at_institution(c, card.institution)]
    sole_at_issuer = len(at_issuer) == 1

    def of_issuer(s: FinanceCardStatement) -> bool:
        return capture_accounts.at_institution(card, s.issuer)

    mails = [
        s
        for s in statements
        if s.received_at is not None
        and (s.account_id == card.id or (s.account_id is None and sole_at_issuer and of_issuer(s)))
    ]
    if not mails:
        return None
    closes = sorted(
        (to_local(s.received_at, tz).date() - timedelta(days=1) for s in mails), reverse=True
    )
    arrived = closes[0] + timedelta(days=1)
    issuer_ok = _ok(s for s in statements if of_issuer(s))
    gap = (
        (issuer_ok[0].due_on - issuer_ok[0].period_end).days if issuer_ok else DEFAULT_DUE_GAP_DAYS
    )
    return Cycle(
        arrived - timedelta(days=1), gap, approx=True, day=_close_day([d.day for d in closes[:6]])
    )


async def _card_rows(
    db: AsyncSession, user_id: str, card_id: str, after: date, through: date
) -> list[FinanceTransaction]:
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.account_id == card_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.occurred_on > after,
            FinanceTransaction.occurred_on <= through,
        )
    )
    return list(result.scalars().all())


async def _side(db: AsyncSession, user_id: str, row: FinanceTransaction) -> str | None:
    """The side a transfer on the card reads as in its email evidence, else ``None``."""
    from app.domains.finance.capture import own_money  # capture imports service

    return await own_money.side_of(db, user_id, row)


async def _is_credit_leg(db: AsyncSession, user_id: str, row: FinanceTransaction) -> bool:
    """A transfer on the card whose email evidence reads as money into it."""
    return await _side(db, user_id, row) == "credit"


async def _owed(
    db: AsyncSession, user_id: str, rows: list[FinanceTransaction]
) -> tuple[int, list[FinanceTransaction]]:
    """Spends minus refunds on the card, and its payment (credit) legs."""
    owed = 0
    credit_legs: list[FinanceTransaction] = []
    for row in rows:
        if row.direction == "transfer":
            side = await _side(db, user_id, row)
            if side == "credit":
                credit_legs.append(row)
                continue
            # Only a transfer whose evidence says money left the card (a wallet load)
            # is owed; one with no readable evidence (typed by hand, pruned) may be a
            # payment, so it never raises the bill.
            if side != "debit" or row.status != "posted":
                continue
            owed += row.amount_minor
            continue
        if row.status != "posted":
            continue
        if row.direction in ("expense", "investment") or (
            row.direction == "family" and row.flow == "out"
        ):
            owed += row.amount_minor
        elif row.direction == "refund":
            owed -= row.amount_minor
    return owed, credit_legs


def _covered_on(rows: Iterable[FinanceTransaction], amount: int) -> date | None:
    """The day the running sum of ``rows`` first reaches ``amount``."""
    total = 0
    for row in sorted(rows, key=lambda r: (r.occurred_on, r.created_at)):
        total += row.amount_minor
        if total >= amount:
            return row.occurred_on
    return None


async def _paid_on(
    db: AsyncSession,
    user_id: str,
    card: FinanceAccount,
    *,
    amount: int,
    closed: date,
    due: date,
    today: date,
) -> date | None:
    last = min(today, due + timedelta(days=PAYMENT_GRACE_DAYS))
    if last <= closed:
        return None
    card_rows = await _card_rows(db, user_id, card.id, closed, last)
    credit_legs = [
        r for r in card_rows if r.direction == "transfer" and await _is_credit_leg(db, user_id, r)
    ]
    result = await db.execute(
        select(FinanceTransaction, FinanceAccount.kind)
        .join(FinanceAccount, FinanceAccount.id == FinanceTransaction.account_id)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.account_id != card.id,
            FinanceTransaction.occurred_on > closed,
            FinanceTransaction.occurred_on <= last,
            FinanceTransaction.direction.in_(("expense", "transfer")),
        )
    )
    to_card: list[FinanceTransaction] = []
    bill_debits: list[FinanceTransaction] = []
    for row, kind in result.tuples():
        if row.direction == "transfer" and row.counter_account_id == card.id:
            to_card.append(row)
        elif (
            kind == "bank"
            and row.amount_minor == amount
            and row.counter_account_id in (None, card.id)
            and reads_card_bill(row.counterparty, row.merchant, row.title)
        ):
            bill_debits.append(row)
    days = [
        _covered_on(credit_legs, amount),
        _covered_on(to_card, amount),
        min((r.occurred_on for r in bill_debits), default=None),
    ]
    seen = [d for d in days if d is not None]
    return min(seen) if seen else None


def _bill(
    card: FinanceAccount,
    *,
    amount: int,
    due: date,
    state: str,
    closes_on: date | None = None,
    approx: bool = False,
    paid_on: date | None = None,
) -> BillDueResponse:
    return BillDueResponse(
        id=f"card:{card.id}:{due.isoformat()}",
        name=card_name(card),
        amount_minor=amount,
        due_on=due,
        recurrence="none",
        is_active=True,
        kind="card",
        account_id=card.id,
        state=state,  # type: ignore[arg-type]
        closes_on=closes_on,
        due_approx=approx,
        paid_on=paid_on,
    )


async def _card_bills(
    db: AsyncSession,
    user_id: str,
    card: FinanceAccount,
    cycle: Cycle,
    statements: list[FinanceCardStatement],
    *,
    today: date,
) -> list[BillDueResponse]:
    before_last, last_close, next_close = last_and_next_close(cycle.anchor, today, cycle.day)
    bills: list[BillDueResponse] = []

    # The closed cycle: its statement when read, else its own spends.
    statement = next(
        (
            s
            for s in _ok(s for s in statements if s.account_id == card.id)
            if abs((s.period_end - last_close).days) <= CLOSE_TOLERANCE_DAYS
        ),
        None,
    )
    if statement is not None:
        amount, due, closed, approx = (
            statement.total_due_minor or 0,
            statement.due_on,
            statement.period_end,
            False,
        )
    else:
        rows = await _card_rows(db, user_id, card.id, before_last, last_close)
        amount, _ = await _owed(db, user_id, rows)
        due, closed = last_close + timedelta(days=cycle.offset_days), last_close
        approx = True  # projected: this close's statement is not read
    if amount > 0:
        paid = await _paid_on(db, user_id, card, amount=amount, closed=closed, due=due, today=today)
        if paid is not None:
            bills.append(
                _bill(card, amount=amount, due=due, state="paid", approx=approx, paid_on=paid)
            )
        elif due >= today:
            bills.append(_bill(card, amount=amount, due=due, state="due", approx=approx))

    # The running cycle: spends minus refunds since the last close, through today.
    rows = await _card_rows(db, user_id, card.id, last_close, today)
    running, _ = await _owed(db, user_id, rows)
    if running > 0:
        bills.append(
            _bill(
                card,
                amount=running,
                due=next_close + timedelta(days=cycle.offset_days),
                state="running",
                closes_on=next_close,
                approx=cycle.approx,
            )
        )
    return bills


async def bills_for(
    db: AsyncSession, user_id: str, *, today: date, through: date
) -> list[BillDueResponse]:
    """Every card bill due from ``today`` through ``through`` (paid ones included)."""
    cards = await _cards(db, user_id)
    if not cards:
        return []
    statements = await _statements(db, user_id)
    tz = await user_tz(db, user_id)
    bills: list[BillDueResponse] = []
    for card in cards:
        cycle = _cycle(card, cards, statements, tz)
        if cycle is None:
            continue
        for bill in await _card_bills(db, user_id, card, cycle, statements, today=today):
            if today <= bill.due_on <= through:
                bills.append(bill)
    return sorted(bills, key=lambda b: (b.due_on, b.name, b.id))
