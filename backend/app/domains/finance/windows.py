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
    """
    candidate = clamp_day(as_of.year, as_of.month, payday_day)
    if candidate <= as_of:
        candidate = add_months(candidate, 1)
    return candidate


def bill_next_due(due_on: date, recurrence: str, today: date) -> date:
    """The bill's next occurrence on/after ``today``.

    A one-off bill keeps its stored date even when overdue (that is the whole
    point of "including overdue"). A monthly bill rolls forward by whole months
    until it reaches today; the stored ``due_on`` is only the anchor.
    """
    if due_on >= today:
        return due_on
    if recurrence != "monthly":
        return due_on
    occurrence = due_on
    while occurrence < today:
        occurrence = add_months(occurrence, 1)
    return occurrence


def bill_occurrence_in_window(
    due_on: date, recurrence: str, today: date, window_end: date
) -> date | None:
    """The one occurrence of a Bill that contributes to this Available window.

    Exactly one occurrence per active Bill is subtracted, which is the honest
    v1 answer: the owner has not told us a Bill was paid, and a window of at
    most one payday period never needs two occurrences of the same monthly
    charge. A one-off bill only counts when its stored date is not in the
    future beyond the window; an overdue one-off still counts.
    """
    if due_on > window_end:
        return None
    if due_on < today and recurrence == "monthly":
        occurrence = bill_next_due(due_on, recurrence, today)
        return occurrence if occurrence <= window_end else None
    return due_on
