"""Pure date arithmetic for Money: the payday window, months and Bill occurrences.

No database and no clock lives here, so every boundary is unit-testable on its
own. Callers resolve "today" through the user-local clock (ADR-0008) and pass it
in; nothing here calls ``date.today()``.
"""

from __future__ import annotations

import calendar
from datetime import date


def clamp_day(year: int, month: int, day: int) -> date:
    """The clamp rule for a day-of-month setting: never overflow the month.

    A payday day of 29 in February 2027 becomes the 28th; a monthly Bill due on
    the 31st becomes the 30th in April. The clamp is visible in the window end,
    not hidden in a stored date.
    """
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(max(day, 1), last_day))


def add_months(value: date, months: int) -> date:
    """Move ``value`` by whole months, keeping its day (clamped to month length)."""
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return clamp_day(year, month, value.day)


def month_start(value: date) -> date:
    return value.replace(day=1)


def month_end_exclusive(value: date) -> date:
    """The first day of the next month (works as a half-open window end)."""
    return add_months(month_start(value), 1)


def recent_month_starts(day: date, months: int) -> list[date]:
    """``months`` month starts ending with ``day``'s month, oldest first."""
    if months < 1:
        raise ValueError("months must be at least 1")
    current = month_start(day)
    return [add_months(current, offset) for offset in range(-(months - 1), 1)]


def next_payday(as_of: date, payday_day: int) -> date:
    """The next payday strictly after ``as_of``, clamped to month length.

    Today is the window start, so a payday that is today has already landed and
    the window runs to next month's payday instead of collapsing to zero days.

    When this month's clamped payday is already past, the next one is computed
    from the **configured** day-of-month in the following month, not from the
    clamped date: a payday set to the 31st must be the 28th in February but the
    31st again in March, not drift back to the 28th for good.
    """
    candidate = clamp_day(as_of.year, as_of.month, payday_day)
    if candidate > as_of:
        return candidate
    following = add_months(month_start(as_of), 1)
    return clamp_day(following.year, following.month, payday_day)


def _monthly_occurrence_on_or_after(anchor: date, today: date) -> date:
    """The first monthly occurrence at/after ``today``, clamped from the anchor.

    The anchor's **day-of-month** is reapplied in every target month; a monthly
    Bill anchored on the 31st is the 28th in February and the 31st again in
    March. Feeding a clamped date back through ``add_months`` would permanently
    drift the Bill earlier, so the target month is always derived from the
    anchor instead.
    """
    months = (today.year - anchor.year) * 12 + (today.month - anchor.month)
    target = add_months(month_start(anchor), months)
    occurrence = clamp_day(target.year, target.month, anchor.day)
    if occurrence >= today:
        return occurrence
    following = add_months(month_start(target), 1)
    return clamp_day(following.year, following.month, anchor.day)


def _yearly_occurrence_on_or_after(anchor: date, today: date) -> date:
    """The first yearly occurrence at/after ``today``, clamped from the anchor.

    As for monthly: the anchor's month and day are reapplied every year, so a
    Feb 29 anchor is the 28th in a common year and the 29th again in a leap year.
    """
    occurrence = clamp_day(today.year, anchor.month, anchor.day)
    if occurrence >= today:
        return occurrence
    return clamp_day(today.year + 1, anchor.month, anchor.day)


def bill_next_due(due_on: date, recurrence: str, today: date) -> date:
    """The bill's next occurrence on/after ``today``.

    A one-off bill keeps its stored date even when overdue (that is the whole
    point of "including overdue"). A monthly or yearly bill rolls forward to its
    next occurrence with the anchor's day (and month) preserved (no clamp drift).
    """
    if due_on >= today:
        return due_on
    if recurrence == "monthly":
        return _monthly_occurrence_on_or_after(due_on, today)
    if recurrence == "yearly":
        return _yearly_occurrence_on_or_after(due_on, today)
    return due_on


def bill_cycle_start(recurrence: str, occurrence: date) -> date:
    """Where the cycle that ends at ``occurrence`` begins (exclusive).

    One period before the occurrence: a month for monthly and one-off Bills, a
    year for yearly. A payment dated after this and up to today is *attached* to
    the cycle (see ``service.bill_cycle_payment``); one dated on this day paid
    the previous cycle.
    """
    return add_months(occurrence, -12 if recurrence == "yearly" else -1)


def bill_occurrence_in_window(
    due_on: date, recurrence: str, today: date, window_end: date
) -> date | None:
    """The one occurrence of a Bill that contributes to this Available window.

    **Monthly and yearly Bills:** an occurrence that has already passed is
    treated as paid for this cycle and only the *next* occurrence is considered;
    if that next occurrence is beyond the window, the Bill contributes nothing.
    The sheet cannot know whether the owner paid it, so assuming a passed charge
    is already dealt with is the conservative-for-double-counting answer, while
    the next occurrence still reserves money for the coming cycle. (A Bill with a
    payee key is further released once its current cycle has an attached payment;
    that needs the ledger, so the service applies it.)

    **One-off Bills:** a stored date in the past is still owed, so an overdue
    one-off counts even after its due date; only a date beyond the window is
    excluded.
    """
    if due_on > window_end:
        return None
    if due_on < today and recurrence in ("monthly", "yearly"):
        occurrence = bill_next_due(due_on, recurrence, today)
        return occurrence if occurrence <= window_end else None
    return due_on
