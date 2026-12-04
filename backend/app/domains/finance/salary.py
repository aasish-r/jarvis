"""The owner's salary, for Available's "after salary" (#558).

HDFC sends no mail for the salary credit; it shows only as the rise in the daily
balance notice. ``capture/balance_notice.py`` measures that rise and records it here
as *learned*; the owner telling the Assistant ("my salary is ₹2,50,000",
``finance.set_salary``) records it as *stated*. One rule decides which wins:

- a learned salary replaces another learned one seen on the same day or later;
- a stated salary replaces anything (it is dated the day it was told);
- a learned salary replaces a stated one only when it landed after the day it was
  told: a later payday's rise. An older rise (a backfill) never overrides the owner.

Kept on ``finance_settings`` (three columns); a read never creates the row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_PAYDAY_DAY,
    FinanceSettings,
)

# A salary lands within this many days of the payday day, either side: balance
# notices learn it only then, and one seen this close before payday has landed.
PAYDAY_WINDOW_DAYS = 5


@dataclass(frozen=True)
class Salary:
    amount_minor: int
    seen_on: date
    stated: bool


async def _row(db: AsyncSession, user_id: str) -> FinanceSettings | None:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    return result.scalar_one_or_none()


async def current(db: AsyncSession, user_id: str) -> Salary | None:
    """The salary "after salary" adds, or ``None`` before one is seen or told."""
    row = await _row(db, user_id)
    if row is None or row.salary_minor is None or row.salary_seen_on is None:
        return None
    return Salary(row.salary_minor, row.salary_seen_on, bool(row.salary_stated))


def _replaces(new: Salary, old: Salary | None) -> bool:
    if old is None or new.stated:
        return True
    if old.stated:
        return new.seen_on > old.seen_on
    return new.seen_on >= old.seen_on


async def record(
    db: AsyncSession, user_id: str, *, amount_minor: int, seen_on: date, stated: bool
) -> bool:
    """Record a learned or stated salary; ``True`` when it became the salary."""
    if amount_minor <= 0:
        raise ValueError("A salary must be more than zero.")
    new = Salary(amount_minor, seen_on, stated)
    if not _replaces(new, await current(db, user_id)):
        return False
    await restore(db, user_id, new)
    return True


async def restore(db: AsyncSession, user_id: str, salary: Salary | None) -> None:
    """Put the salary back exactly (undo); ``None`` clears it. No precedence rule."""
    row = await _row(db, user_id)
    if row is None:
        if salary is None:
            return
        row = FinanceSettings(
            user_id=user_id,
            payday_day=DEFAULT_PAYDAY_DAY,
            buffer_minor=DEFAULT_BUFFER_MINOR,
            currency=DEFAULT_CURRENCY,
        )
        db.add(row)
    row.salary_minor = salary.amount_minor if salary else None
    row.salary_seen_on = salary.seen_on if salary else None
    row.salary_stated = salary.stated if salary else False
    await db.flush()
