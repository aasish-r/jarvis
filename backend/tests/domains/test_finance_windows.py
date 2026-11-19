"""Pure payday-window and Bill-occurrence arithmetic for Money (#326).

No database and no clock: every boundary here is a pure function of the date the
caller passes, which is what keeps Available explainable and testable.
"""

from datetime import date

import pytest

from app.domains.finance import windows


def test_clamp_day_never_overflows_the_month():
    assert windows.clamp_day(2027, 2, 29) == date(2027, 2, 28)
    assert windows.clamp_day(2026, 4, 31) == date(2026, 4, 30)
    assert windows.clamp_day(2026, 11, 29) == date(2026, 11, 29)


def test_next_payday_is_strictly_after_today():
    assert windows.next_payday(date(2026, 10, 30), 29) == date(2026, 11, 29)
    assert windows.next_payday(date(2026, 11, 1), 29) == date(2026, 11, 29)
    assert windows.next_payday(date(2026, 11, 28), 29) == date(2026, 11, 29)


def test_next_payday_on_payday_moves_to_next_month():
    # The salary that landed today is already in the bank; the window is the
    # next period, never a zero-day window.
    assert windows.next_payday(date(2026, 11, 29), 29) == date(2026, 12, 29)


def test_next_payday_clamps_to_month_length():
    assert windows.next_payday(date(2027, 2, 1), 29) == date(2027, 2, 28)
    assert windows.next_payday(date(2026, 4, 1), 31) == date(2026, 4, 30)


def test_month_arithmetic_across_year_boundaries():
    assert windows.add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert windows.month_end_exclusive(date(2026, 12, 3)) == date(2027, 1, 1)
    assert windows.recent_month_starts(date(2027, 2, 10), 3) == [
        date(2026, 12, 1),
        date(2027, 1, 1),
        date(2027, 2, 1),
    ]


def test_one_off_bill_counts_when_overdue_and_not_beyond_the_window():
    today, window_end = date(2026, 10, 30), date(2026, 11, 29)

    assert windows.bill_occurrence_in_window(date(2026, 10, 1), "none", today, window_end) == date(
        2026, 10, 1
    )
    assert windows.bill_occurrence_in_window(date(2026, 11, 5), "none", today, window_end) == date(
        2026, 11, 5
    )
    assert windows.bill_occurrence_in_window(date(2026, 12, 5), "none", today, window_end) is None


def test_monthly_bill_rolls_to_its_next_occurrence_within_the_window():
    today, window_end = date(2026, 10, 30), date(2026, 11, 29)

    # Stored anchor is this month's already-due date; the window gets the next
    # monthly occurrence, not the old one.
    assert windows.bill_occurrence_in_window(
        date(2026, 10, 5), "monthly", today, window_end
    ) == date(2026, 11, 5)
    assert windows.bill_occurrence_in_window(
        date(2026, 11, 5), "monthly", today, window_end
    ) == date(2026, 11, 5)
    assert (
        windows.bill_occurrence_in_window(date(2026, 9, 5), "monthly", today, date(2026, 10, 20))
        is None
    )


def test_bill_next_due_keeps_overdue_one_offs_visible():
    today = date(2026, 10, 30)

    assert windows.bill_next_due(date(2026, 10, 2), "none", today) == date(2026, 10, 2)
    assert windows.bill_next_due(date(2026, 10, 2), "monthly", today) == date(2026, 11, 2)


@pytest.mark.parametrize("months", [0, -1])
def test_recent_month_starts_rejects_a_non_positive_range(months):
    with pytest.raises(ValueError):
        windows.recent_month_starts(date(2026, 10, 30), months)


def test_next_payday_rollover_uses_the_configured_day_not_the_clamp():
    """A clamped payday must not drift: Feb 28 does not make March the 28th."""
    assert windows.next_payday(date(2027, 2, 28), 29) == date(2027, 3, 29)
    assert windows.next_payday(date(2026, 4, 30), 31) == date(2026, 5, 31)
    assert windows.next_payday(date(2026, 2, 28), 31) == date(2026, 3, 31)


def test_next_payday_rollover_across_a_year_boundary():
    assert windows.next_payday(date(2026, 12, 31), 29) == date(2027, 1, 29)
    assert windows.next_payday(date(2026, 12, 31), 31) == date(2027, 1, 31)


def test_monthly_bill_keeps_its_anchor_day_of_month_across_clamps():
    """Jan 31 can be Feb 28, but March is the 31st again — never a drift chain."""
    assert windows.bill_next_due(date(2026, 1, 31), "monthly", date(2026, 2, 1)) == date(
        2026, 2, 28
    )
    assert windows.bill_next_due(date(2026, 1, 31), "monthly", date(2026, 3, 1)) == date(
        2026, 3, 31
    )
    assert windows.bill_next_due(date(2026, 1, 31), "monthly", date(2026, 4, 1)) == date(
        2026, 4, 30
    )
    assert windows.bill_next_due(date(2026, 1, 31), "monthly", date(2027, 2, 1)) == date(
        2027, 2, 28
    )
    assert windows.bill_next_due(date(2026, 3, 31), "monthly", date(2026, 4, 1)) == date(
        2026, 4, 30
    )
    assert windows.bill_next_due(date(2026, 3, 31), "monthly", date(2026, 5, 1)) == date(
        2026, 5, 31
    )


def test_monthly_bill_occurrence_past_cycle_counts_only_the_next_occurrence():
    """A passed monthly occurrence is treated as paid for this cycle."""
    assert windows.bill_occurrence_in_window(
        date(2026, 1, 31), "monthly", date(2026, 2, 10), date(2026, 2, 28)
    ) == date(2026, 2, 28)
    # The next occurrence is outside the window, so this cycle contributes nothing.
    assert (
        windows.bill_occurrence_in_window(
            date(2026, 1, 31), "monthly", date(2026, 3, 5), date(2026, 3, 15)
        )
        is None
    )
    assert windows.bill_occurrence_in_window(
        date(2026, 1, 31), "monthly", date(2026, 3, 5), date(2026, 3, 31)
    ) == date(2026, 3, 31)


def test_overdue_one_off_bill_still_counts_in_the_window():
    assert windows.bill_occurrence_in_window(
        date(2026, 1, 31), "none", date(2026, 2, 10), date(2026, 2, 28)
    ) == date(2026, 1, 31)


# --- Yearly Bills (#519) ------------------------------------------------------


def test_yearly_bill_rolls_to_its_next_anniversary():
    today = date(2026, 11, 19)

    assert windows.bill_next_due(date(2025, 12, 3), "yearly", today) == date(2026, 12, 3)
    assert windows.bill_next_due(date(2025, 11, 19), "yearly", today) == date(2026, 11, 19)
    assert windows.bill_next_due(date(2025, 11, 18), "yearly", today) == date(2027, 11, 18)
    # An anchor still in the future is the next due date as stored.
    assert windows.bill_next_due(date(2027, 3, 1), "yearly", today) == date(2027, 3, 1)


def test_yearly_bill_keeps_its_leap_day_anchor_across_clamps():
    # Feb 29 is the 28th in a common year and the 29th again in the next leap year.
    anchor = date(2024, 2, 29)

    assert windows.bill_next_due(anchor, "yearly", date(2026, 3, 1)) == date(2027, 2, 28)
    assert windows.bill_next_due(anchor, "yearly", date(2027, 3, 1)) == date(2028, 2, 29)


def test_yearly_bill_reserves_only_when_its_anniversary_is_inside_the_window():
    today, window_end = date(2026, 11, 19), date(2026, 12, 29)

    assert windows.bill_occurrence_in_window(
        date(2025, 12, 3), "yearly", today, window_end
    ) == date(2026, 12, 3)
    # Passed this year (treated as paid for the cycle); next year's is far away.
    assert windows.bill_occurrence_in_window(date(2026, 11, 2), "yearly", today, window_end) is None
    # Anniversary just past the window.
    assert (
        windows.bill_occurrence_in_window(date(2025, 12, 30), "yearly", today, window_end) is None
    )
    assert windows.bill_occurrence_in_window(
        date(2026, 12, 29), "yearly", today, window_end
    ) == date(2026, 12, 29)


def test_bill_cycle_starts_one_period_before_the_occurrence():
    assert windows.bill_cycle_start("monthly", date(2026, 12, 3)) == date(2026, 11, 3)
    assert windows.bill_cycle_start("yearly", date(2026, 12, 3)) == date(2025, 12, 3)
    # A one-off Bill's cycle is the month before its date.
    assert windows.bill_cycle_start("none", date(2026, 12, 3)) == date(2026, 11, 3)
    # Clamps like every other month arithmetic.
    assert windows.bill_cycle_start("monthly", date(2026, 3, 31)) == date(2026, 2, 28)
