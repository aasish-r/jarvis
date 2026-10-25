"""Shared recurrence-rule math: masks, occurrence dates, next date, validation, label.

This is the model-independent seam for anything that repeats on a calendar: the
Planner's slot series and the tasks domain's repeat rule both delegate here, so
the occurrence arithmetic exists once. It is pure — stdlib only, no domain
imports, no database, no clock reads. The caller passes the rule (including its
anchor date) and the day to inspect.

Vocabulary mirrors the Planner's stored rule (``freq``, ``interval``, a
Mon-first ``MTWTFSS`` ``dow_mask``, ``month_day``, an inclusive ``until`` and an
occurrence ``count``), with ``start_date`` as the rule's anchor. Occurrence math
is the plain "dates this rule allows": unlike the Planner's series materializer,
the anchor date is not forced to be an occurrence, which is exactly what the
task feature needs ("pay rent on the 1st" created on the 20th starts on the 1st).
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

FREQUENCIES: tuple[str, ...] = ("daily", "weekly", "monthly")
RecurrenceFreq = Literal["daily", "weekly", "monthly"]

#: Mon-first weekday abbreviations, the order the ``dow_mask`` uses.
WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
#: The canonical character per weekday in a ``MTWTFSS`` mask; ``-`` turns it off.
MASK_CHARS = "MTWTFSS"
#: The "Weekdays" preset: weekly on Mon–Fri, interval 1.
WEEKDAY_PRESET: tuple[int, ...] = (0, 1, 2, 3, 4)


@dataclass(frozen=True)
class RecurrenceRule:
    """A repeat rule in storage shape. ``start_date`` anchors the interval grid."""

    freq: str
    interval: int = 1
    dow_mask: str | None = None
    month_day: int | None = None
    until: date | None = None
    count: int | None = None
    start_date: date | None = None


def weekdays_from_mask(mask: str | None) -> list[int]:
    """The weekday indexes (0=Mon) a ``MTWTFSS`` mask turns on."""
    if not mask:
        return []
    return [index for index, char in enumerate(mask) if char != "-"]


def mask_from_weekdays(weekdays: Iterable[int]) -> str:
    """The ``MTWTFSS`` mask for a set of weekday indexes (0=Mon)."""
    selected = set(weekdays)
    return "".join(MASK_CHARS[index] if index in selected else "-" for index in range(7))


def mask_is_valid(mask: str | None) -> bool:
    """True when ``mask`` is a well-formed 7-slot ``MTWTFSS`` mask with an on-day."""
    if not isinstance(mask, str) or len(mask) != 7:
        return False
    if any(char != "-" and char != MASK_CHARS[index] for index, char in enumerate(mask)):
        return False
    return bool(weekdays_from_mask(mask))


def _ordinal(value: int) -> str:
    suffix = "th" if 10 <= value % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


def weekday_summary(mask: str | None) -> str:
    weekdays = weekdays_from_mask(mask)
    if tuple(weekdays) == WEEKDAY_PRESET:
        return "Weekdays"
    return ", ".join(WEEKDAY_LABELS[day] for day in weekdays) or "Weekly"


def cadence_label(rule: RecurrenceRule) -> str:
    """A short human label for a rule, e.g. ``Mon, Wed, Fri`` or ``Every 2 weeks``.

    Weekly intervals deliberately drop the weekday list here (``Every 2 weeks``);
    callers that want it appended, such as the Planner's shipped cadence, build
    that on top. The remaining forms match the Planner's existing labels exactly.
    """
    interval = max(1, rule.interval)
    if rule.freq == "daily":
        return "Daily" if interval == 1 else f"Every {interval} days"
    if rule.freq == "weekly":
        if interval > 1:
            return f"Every {interval} weeks"
        return weekday_summary(rule.dow_mask)
    if rule.freq == "monthly":
        if rule.month_day is None:
            return "Monthly"
        if interval == 1:
            return f"Monthly on the {_ordinal(rule.month_day)}"
        return f"Every {interval} months on the {_ordinal(rule.month_day)}"
    return rule.freq.title()


def _month_day_or_none(year: int, month: int, day: int) -> date | None:
    last = calendar.monthrange(year, month)[1]
    if day > last:
        return None
    return date(year, month, day)


def _month_index(value: date) -> int:
    return value.year * 12 + value.month - 1


def _month_start(index: int) -> date:
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def _week_start(value: date) -> date:
    return value - timedelta(days=value.weekday())


def _weekdays_for(rule: RecurrenceRule) -> list[int]:
    """The rule's active weekdays; a weekly rule without a mask repeats on its anchor day."""
    start = _anchor(rule)
    return sorted(weekdays_from_mask(rule.dow_mask)) or [start.weekday()]


def _anchor(rule: RecurrenceRule) -> date:
    if rule.start_date is None:
        raise ValueError("recurrence occurrence math needs a start date")
    return rule.start_date


def occurrence_dates(rule: RecurrenceRule, through: date) -> list[date]:
    """Every plain rule date in ``[rule.start_date, min(through, rule.until)]``.

    Occurrence ``count`` caps the result from the rule's start; months without a
    monthly ``month_day`` are skipped. The start date is not forced in: use the
    Planner wrapper for its RFC 5545 "start date is always an occurrence" rule.
    """
    start = _anchor(rule)
    interval = max(1, rule.interval)
    window_end = through
    if rule.until is not None and rule.until < window_end:
        window_end = rule.until
    if window_end < start:
        return []

    dates: list[date] = []
    if rule.freq == "daily":
        current = start
        while current <= window_end:
            dates.append(current)
            current += timedelta(days=interval)
    elif rule.freq == "weekly":
        week_start = _week_start(start)
        while week_start <= window_end:
            for weekday in _weekdays_for(rule):
                candidate = week_start + timedelta(days=weekday)
                if start <= candidate <= window_end:
                    dates.append(candidate)
            week_start += timedelta(weeks=interval)
        dates.sort()
    elif rule.freq == "monthly":
        if rule.month_day is None:
            return []
        month = _month_index(start)
        while _month_start(month) <= window_end:
            candidate = _month_day_or_none(
                _month_start(month).year, _month_start(month).month, rule.month_day
            )
            if candidate is not None and start <= candidate <= window_end:
                dates.append(candidate)
            month += interval
        dates.sort()
    else:
        return []

    if rule.count is not None:
        dates = dates[: max(0, rule.count)]
    return dates


def next_occurrence(rule: RecurrenceRule, on_or_after: date) -> date | None:
    """The first rule date on or after ``on_or_after``, or None when the rule is spent.

    Same-day matches count; the anchor date is not special-cased, so a monthly
    rule anchored mid-month returns its first real day of month. ``until`` is
    inclusive and ``count`` counts occurrences from the anchor.
    """
    start = _anchor(rule)
    floor = max(start, on_or_after)
    if rule.until is not None and floor > rule.until:
        return None

    candidate = _first_rule_date(rule, floor)
    if candidate is None:
        return None
    if rule.until is not None and candidate > rule.until:
        return None
    if rule.count is not None and _occurrence_index(rule, candidate) > max(0, rule.count):
        return None
    return candidate


def _first_rule_date(rule: RecurrenceRule, floor: date) -> date | None:
    """First plain rule date at or after ``floor`` (ignoring until/count)."""
    start = _anchor(rule)
    interval = max(1, rule.interval)
    if rule.freq == "daily":
        steps = -(-(floor - start).days // interval)
        return start + timedelta(days=steps * interval)
    if rule.freq == "weekly":
        anchor_week = _week_start(start)
        weeks = max(0, (floor - anchor_week).days // 7)
        step = -(-weeks // interval)
        weekdays = _weekdays_for(rule)
        while True:
            week_start = anchor_week + timedelta(weeks=step * interval)
            for weekday in weekdays:
                candidate = week_start + timedelta(days=weekday)
                if candidate >= floor and candidate >= start:
                    return candidate
            step += 1
    if rule.freq == "monthly":
        day = rule.month_day
        if day is None or not 1 <= day <= 31:
            return None
        start_month = _month_index(start)
        months = max(0, _month_index(floor) - start_month)
        step = -(-months // interval)
        while True:
            index = start_month + step * interval
            first = _month_start(index)
            candidate = _month_day_or_none(first.year, first.month, day)
            if candidate is not None and candidate >= floor and candidate >= start:
                return candidate
            step += 1
    return None


def _occurrence_index(rule: RecurrenceRule, candidate: date) -> int:
    """1-based position of ``candidate`` among the plain rule dates from the anchor."""
    start = _anchor(rule)
    interval = max(1, rule.interval)
    if rule.freq == "daily":
        return (candidate - start).days // interval + 1
    if rule.freq == "weekly":
        anchor_week = _week_start(start)
        weekdays = _weekdays_for(rule)
        steps = (candidate - anchor_week).days // 7 // interval
        skipped_first = sum(
            1 for weekday in weekdays if anchor_week + timedelta(days=weekday) < start
        )
        position = weekdays.index(candidate.weekday()) + 1
        return steps * len(weekdays) - skipped_first + position
    if rule.freq == "monthly":
        day = rule.month_day or 0
        start_month = _month_index(start)
        steps = (_month_index(candidate) - start_month) // interval
        prior = 0
        for step in range(steps):
            first = _month_start(start_month + step * interval)
            if _month_day_or_none(first.year, first.month, day) is None:
                continue
            if step == 0 and day < start.day:
                continue
            prior += 1
        return prior + 1
    return 1


def validate_rule(rule: RecurrenceRule, *, today: date) -> None:
    """Raise ``ValueError`` for a rule the product could not have meant.

    Field-level consistency only: frequency vs. mask/day, mask format, interval
    and count positivity, and an end date that has not already passed (``until``
    is inclusive, so ``today`` is still a valid end date) and is not before the
    rule's first occurrence (``until`` before ``start_date`` could never produce
    a date, so it is rejected up front rather than silently yielding nothing).
    """
    if rule.freq not in FREQUENCIES:
        raise ValueError(f"unknown repeat frequency {rule.freq!r}")
    if rule.interval < 1:
        raise ValueError("repeat interval must be at least 1")
    if rule.dow_mask is not None:
        well_formed = isinstance(rule.dow_mask, str) and len(rule.dow_mask) == 7
        if well_formed:
            well_formed = all(
                char == "-" or char == MASK_CHARS[index] for index, char in enumerate(rule.dow_mask)
            )
        if not well_formed:
            raise ValueError("dow_mask must be 7 characters in MTWTFSS order, '-' for off days")
    if rule.freq != "weekly" and rule.dow_mask is not None:
        raise ValueError("only a weekly repeat may set a weekday mask")
    if rule.freq == "monthly":
        if rule.month_day is None or not 1 <= rule.month_day <= 31:
            raise ValueError("monthly repeat requires a day of the month between 1 and 31")
    elif rule.month_day is not None:
        raise ValueError("only a monthly repeat may set a day of the month")
    if rule.freq == "weekly" and not weekdays_from_mask(rule.dow_mask):
        raise ValueError("weekly repeat requires at least one weekday")
    if rule.count is not None and rule.count < 1:
        raise ValueError("repeat count must be at least 1")
    if rule.until is not None and rule.until < today:
        raise ValueError("repeat end date must not be in the past")
    if rule.until is not None and rule.start_date is not None and rule.until < rule.start_date:
        raise ValueError("repeat end date must not be before its first occurrence")


__all__ = [
    "FREQUENCIES",
    "MASK_CHARS",
    "WEEKDAY_LABELS",
    "WEEKDAY_PRESET",
    "RecurrenceFreq",
    "RecurrenceRule",
    "cadence_label",
    "mask_from_weekdays",
    "mask_is_valid",
    "next_occurrence",
    "occurrence_dates",
    "validate_rule",
    "weekday_summary",
    "weekdays_from_mask",
]
