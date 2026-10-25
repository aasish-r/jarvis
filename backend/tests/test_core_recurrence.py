"""Shared core recurrence math (#239): masks, occurrence dates, next date, validation, label.

This is the model-independent seam the recurring-task feature uses. The Planner's
recurrence module delegates here, so these tests double as the prior-art contract
for that extraction; planner-specific behavior (the start date is always an
occurrence) is pinned in ``test_planner_recurrence.py``.
"""

from __future__ import annotations

import ast
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.core import recurrence
from app.core.recurrence import (
    RecurrenceRule,
    cadence_label,
    mask_from_weekdays,
    next_occurrence,
    occurrence_dates,
    validate_rule,
    weekdays_from_mask,
)

MONDAY = date(2026, 9, 14)
TODAY = MONDAY


def rule(freq: str = "weekly", *, start: date = MONDAY, **overrides) -> RecurrenceRule:
    fields: dict = {"freq": freq, "start_date": start}
    fields.update(overrides)
    return RecurrenceRule(**fields)


# --- Weekday masks -----------------------------------------------------------


def test_weekday_mask_round_trips():
    assert weekdays_from_mask("MTWTF--") == [0, 1, 2, 3, 4]
    assert weekdays_from_mask("-W--F--") == [1, 4]
    assert weekdays_from_mask(None) == []
    assert mask_from_weekdays([0, 2, 4]) == "M-W-F--"
    assert mask_from_weekdays([]) == "-------"


# --- Cadence label -----------------------------------------------------------


def test_cadence_labels_cover_every_frequency():
    assert cadence_label(rule("daily")) == "Daily"
    assert cadence_label(rule("daily", interval=3)) == "Every 3 days"
    assert cadence_label(rule("weekly", dow_mask="MTWTF--")) == "Weekdays"
    assert cadence_label(rule("weekly", dow_mask="M-W-F--")) == "Mon, Wed, Fri"
    assert cadence_label(rule("weekly", dow_mask="M------", interval=2)) == "Every 2 weeks"
    assert cadence_label(rule("weekly", dow_mask=None)) == "Weekly"
    assert cadence_label(rule("monthly", month_day=1)) == "Monthly on the 1st"
    assert cadence_label(rule("monthly", month_day=11)) == "Monthly on the 11th"
    assert cadence_label(rule("monthly", month_day=13)) == "Monthly on the 13th"
    assert cadence_label(rule("monthly", month_day=22)) == "Monthly on the 22nd"
    assert cadence_label(rule("monthly", month_day=1, interval=2)) == ("Every 2 months on the 1st")
    assert cadence_label(rule("monthly")) == "Monthly"


# --- Occurrence dates (plain rule dates, no forced start) --------------------


def test_daily_occurrences_honour_interval_end_and_count():
    assert occurrence_dates(rule("daily"), date(2026, 9, 17)) == [
        date(2026, 9, 14),
        date(2026, 9, 15),
        date(2026, 9, 16),
        date(2026, 9, 17),
    ]
    assert occurrence_dates(rule("daily", interval=2, count=3), date(2026, 9, 30)) == [
        date(2026, 9, 14),
        date(2026, 9, 16),
        date(2026, 9, 18),
    ]
    assert occurrence_dates(rule("daily", until=date(2026, 9, 16)), date(2026, 9, 30)) == [
        date(2026, 9, 14),
        date(2026, 9, 15),
        date(2026, 9, 16),
    ]
    assert occurrence_dates(rule("daily", start=date(2026, 9, 20)), date(2026, 9, 17)) == []


def test_weekly_occurrences_respect_interval_and_weekdays():
    assert occurrence_dates(rule("weekly", dow_mask="M-W-F--"), date(2026, 9, 27)) == [
        date(2026, 9, 14),
        date(2026, 9, 16),
        date(2026, 9, 18),
        date(2026, 9, 21),
        date(2026, 9, 23),
        date(2026, 9, 25),
    ]
    assert occurrence_dates(rule("weekly", interval=2, dow_mask="M------"), date(2026, 10, 31)) == [
        date(2026, 9, 14),
        date(2026, 9, 28),
        date(2026, 10, 12),
        date(2026, 10, 26),
    ]


def test_weekly_occurrence_dates_do_not_force_the_start_date():
    # The shared math is plain rule dates; the Planner wrapper adds its RFC 5545
    # "start date is always an occurrence" rule around this.
    wednesday = date(2026, 9, 16)
    dates = occurrence_dates(rule("weekly", start=wednesday, dow_mask="M---F--"), date(2026, 9, 27))
    assert dates == [date(2026, 9, 18), date(2026, 9, 21), date(2026, 9, 25)]


def test_weekly_occurrences_fall_back_to_the_start_weekday_without_a_mask():
    wednesday = date(2026, 9, 16)
    assert occurrence_dates(rule("weekly", start=wednesday, dow_mask=None), date(2026, 9, 30)) == [
        date(2026, 9, 16),
        date(2026, 9, 23),
        date(2026, 9, 30),
    ]


def test_monthly_occurrences_skip_months_without_the_configured_day():
    assert occurrence_dates(
        rule("monthly", start=date(2026, 1, 31), month_day=31), date(2026, 5, 31)
    ) == [date(2026, 1, 31), date(2026, 3, 31), date(2026, 5, 31)]
    assert occurrence_dates(
        rule("monthly", start=date(2026, 1, 15), month_day=15, interval=2), date(2026, 5, 15)
    ) == [date(2026, 1, 15), date(2026, 3, 15), date(2026, 5, 15)]
    assert occurrence_dates(
        rule("monthly", start=date(2026, 1, 20), month_day=1), date(2026, 3, 1)
    ) == [date(2026, 2, 1), date(2026, 3, 1)]


def test_unknown_frequency_yields_no_occurrences():
    assert occurrence_dates(RecurrenceRule(freq="yearly", start_date=MONDAY), TODAY) == []


# --- Next occurrence ---------------------------------------------------------


def test_next_occurrence_counts_a_same_day_match():
    assert next_occurrence(rule("daily"), MONDAY) == MONDAY
    weekly = rule("weekly", dow_mask="M-W-F--")
    assert next_occurrence(weekly, MONDAY) == MONDAY
    assert next_occurrence(rule("weekly", dow_mask="M-W-F--"), date(2026, 9, 16)) == date(
        2026, 9, 16
    )
    monthly = rule("monthly", month_day=15, start=date(2026, 1, 15))
    assert next_occurrence(monthly, date(2026, 1, 15)) == date(2026, 1, 15)


def test_next_occurrence_weekly_mask_picks_the_first_matching_weekday():
    weekly = rule("weekly", dow_mask="M-W-F--")
    assert next_occurrence(weekly, date(2026, 9, 15)) == date(2026, 9, 16)
    assert next_occurrence(weekly, date(2026, 9, 17)) == date(2026, 9, 18)
    assert next_occurrence(weekly, date(2026, 9, 19)) == date(2026, 9, 21)


def test_next_occurrence_never_returns_a_non_rule_start_date():
    wednesday = date(2026, 9, 16)
    weekly = rule("weekly", start=wednesday, dow_mask="M---F--")
    assert next_occurrence(weekly, wednesday) == date(2026, 9, 18)
    assert next_occurrence(weekly, date(2026, 9, 14)) == date(2026, 9, 18)


def test_next_occurrence_steps_interval_greater_than_one():
    daily = rule("daily", interval=2)
    assert next_occurrence(daily, date(2026, 9, 15)) == date(2026, 9, 16)
    assert next_occurrence(daily, date(2026, 9, 16)) == date(2026, 9, 16)
    assert next_occurrence(daily, date(2026, 9, 17)) == date(2026, 9, 18)

    biweekly = rule("weekly", interval=2, dow_mask="M------")
    assert next_occurrence(biweekly, date(2026, 9, 15)) == date(2026, 9, 28)
    assert next_occurrence(biweekly, date(2026, 9, 28)) == date(2026, 9, 28)

    monthly = rule("monthly", month_day=15, start=date(2026, 1, 15), interval=2)
    assert next_occurrence(monthly, date(2026, 2, 1)) == date(2026, 3, 15)
    assert next_occurrence(monthly, date(2026, 3, 15)) == date(2026, 3, 15)


def test_next_occurrence_monthly_skips_months_without_the_day():
    monthly = rule("monthly", start=date(2026, 1, 31), month_day=31)
    assert next_occurrence(monthly, date(2026, 2, 1)) == date(2026, 3, 31)
    assert next_occurrence(monthly, date(2026, 4, 1)) == date(2026, 5, 31)


def test_next_occurrence_starts_on_the_first_rule_date_after_a_mid_month_anchor():
    # "Pay rent on the 1st" created on the 20th starts on the 1st, not today.
    monthly = rule("monthly", start=date(2026, 1, 20), month_day=1)
    assert next_occurrence(monthly, date(2026, 1, 20)) == date(2026, 2, 1)


def test_next_occurrence_respects_an_inclusive_until_date():
    daily = rule("daily", until=date(2026, 9, 16))
    assert next_occurrence(daily, date(2026, 9, 16)) == date(2026, 9, 16)
    assert next_occurrence(daily, date(2026, 9, 17)) is None
    assert next_occurrence(daily, date(2026, 9, 20)) is None


def test_next_occurrence_respects_the_occurrence_count():
    daily = rule("daily", count=3)
    assert next_occurrence(daily, date(2026, 9, 16)) == date(2026, 9, 16)
    assert next_occurrence(daily, date(2026, 9, 17)) is None

    weekly = rule("weekly", start=date(2026, 9, 16), dow_mask="M------", count=1)
    assert next_occurrence(weekly, date(2026, 9, 16)) == date(2026, 9, 21)
    assert next_occurrence(weekly, date(2026, 9, 22)) is None


def test_next_occurrence_requires_a_start_date():
    with pytest.raises(ValueError, match="start date"):
        next_occurrence(RecurrenceRule(freq="daily"), MONDAY)


def test_next_occurrence_matches_scanning_the_rule_window():
    """Cross-check the arithmetic against the generated occurrence list."""
    probes = [
        rule("daily", interval=2),
        rule("weekly", dow_mask="M-W-F--"),
        rule("weekly", start=date(2026, 9, 16), dow_mask="M------", interval=2),
        rule("monthly", start=date(2026, 1, 31), month_day=31),
        rule("monthly", start=date(2026, 1, 20), month_day=1),
        rule("monthly", start=date(2026, 1, 15), month_day=15, interval=2),
        rule("daily", count=3),
        rule("daily", until=date(2026, 9, 16)),
        rule("weekly", start=date(2026, 9, 16), dow_mask="M------", count=1),
    ]
    for probe in probes:
        anchor = probe.start_date
        assert anchor is not None
        for offset in (0, 1, 2, 7, 14, 30, 60, 400):
            on_or_after = anchor + timedelta(days=offset)
            horizon = on_or_after + timedelta(days=800)
            expected = next(
                (day for day in occurrence_dates(probe, horizon) if day >= on_or_after), None
            )
            assert next_occurrence(probe, on_or_after) == expected


# --- Validation --------------------------------------------------------------


@pytest.mark.parametrize(
    "consistent",
    [
        rule("daily"),
        rule("daily", interval=3),
        rule("weekly", dow_mask="M-W-F--"),
        rule("weekly", interval=2, dow_mask="M------"),
        rule("monthly", month_day=1),
        rule("monthly", interval=2, month_day=31),
        rule("daily", until=TODAY),
        rule("daily", count=1),
        rule("weekly", dow_mask="MTWTFSS", until=TODAY),
        rule("daily", start=TODAY, until=TODAY),  # same-day end is valid
        rule("weekly", start=date(2026, 9, 21), until=date(2026, 9, 28), dow_mask="M------"),
    ],
)
def test_validate_rule_accepts_consistent_rules(consistent):
    validate_rule(consistent, today=TODAY)


@pytest.mark.parametrize(
    ("inconsistent", "match"),
    [
        (rule("weekly"), "weekday"),
        (rule("weekly", dow_mask="-------"), "weekday"),
        (rule("monthly"), "monthly"),
        (rule("monthly", month_day=0), "monthly"),
        (rule("monthly", month_day=32), "monthly"),
        (rule("daily", dow_mask="M------"), "weekly"),
        (rule("daily", month_day=1), "monthly"),
        (rule("weekly", dow_mask="M------", month_day=1), "monthly"),
        (rule("daily", interval=0), "interval"),
        (rule("daily", interval=-2), "interval"),
        (rule("weekly", dow_mask="M-W"), "dow_mask"),
        (rule("weekly", dow_mask="M-W-F-X"), "dow_mask"),
        (rule("weekly", dow_mask="X------"), "dow_mask"),
        (rule("weekly", dow_mask="TM-----"), "dow_mask"),
        (rule("daily", count=0), "count"),
        (rule("daily", count=-3), "count"),
        (rule("daily", until=date(2026, 9, 13)), "past"),
        # A future end date can still precede the rule's first occurrence: the
        # rule could never produce a date, so validation rejects it up front.
        (
            rule("weekly", start=date(2026, 9, 21), until=date(2026, 9, 18), dow_mask="M------"),
            "first occurrence",
        ),
        (RecurrenceRule(freq="yearly"), "frequency"),
    ],
)
def test_validate_rule_rejects_inconsistent_rules(inconsistent, match):
    with pytest.raises(ValueError, match=match):
        validate_rule(inconsistent, today=TODAY)


# --- Seam constraints --------------------------------------------------------


def test_core_module_has_no_domain_or_database_imports():
    tree = ast.parse(Path(recurrence.__file__).read_text())
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not [name for name in imported if name.startswith("app.domains")]
    assert not [name for name in imported if name.startswith(("sqlalchemy", "app.core.db"))]


def test_planner_recurrence_reexports_the_shared_helper():
    from app.domains.planner import recurrence as planner_recurrence

    assert planner_recurrence.mask_from_weekdays is mask_from_weekdays
    assert planner_recurrence.weekdays_from_mask is weekdays_from_mask
    assert planner_recurrence.RecurrenceRule is RecurrenceRule
    assert planner_recurrence.next_occurrence is next_occurrence
    assert planner_recurrence.validate_rule is validate_rule
