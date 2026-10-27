"""Bridge between the task wire shape and the shared core recurrence math.

The stored rule lives on the internal ``TaskSeries`` anchor. The wire accepts a
weekday list (Mon=0) because that is what a person and the UI edit, while the
Planner-compatible storage uses a ``MTWTFSS`` mask; this module owns that one
conversion plus the rule validation and the human label, delegating every date
calculation to ``app.core.recurrence`` so the occurrence arithmetic exists once.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from app.core.recurrence import (
    RecurrenceRule,
    cadence_label,
    mask_from_weekdays,
    next_occurrence,
    validate_rule,
    weekdays_from_mask,
)
from app.domains.tasks.quota import (
    CADENCE_DATE_SET,
    CADENCE_QUOTA,
    PERIOD_WEEK,
    is_quota_series,
    quota_label,
    validate_quota,
)
from app.domains.tasks.schemas import RepeatRuleInput

if TYPE_CHECKING:
    from app.domains.tasks.models import TaskSeries

#: Weekday index range accepted from the wire (Mon=0 .. Sun=6).
WEEKDAY_COUNT = 7

#: Anchor template columns a from-now occurrence edit propagates to the series,
#: so future occurrences inherit the change.
OCCURRENCE_TEMPLATE_FIELDS: frozenset[str] = frozenset(
    {
        "title",
        "description",
        "priority",
        "life_area",
        "goal_id",
        "estimated_minutes",
        "effort_level",
        "effort_category",
        "scheduled_time",
    }
)

#: Anchor columns a repeat-rule edit or a stop rewrites; the undo snapshot set.
SERIES_RULE_FIELDS: frozenset[str] = frozenset(
    {
        "freq",
        "interval",
        "dow_mask",
        "month_day",
        "until",
        "count",
        "start_date",
        "materialized_through",
        "ended_at",
    }
)


def parse_repeat(repeat: RepeatRuleInput | dict[str, Any]) -> RepeatRuleInput:
    """Accept either the typed model (Capability) or a JSON dict (REST/dispatcher)."""
    if isinstance(repeat, RepeatRuleInput):
        return repeat
    return RepeatRuleInput.model_validate(repeat)


def _mask_from_weekdays(weekdays: list[int] | None) -> str | None:
    """The stored ``MTWTFSS`` mask for a wire weekday list, rejecting bad indexes."""
    if weekdays is None:
        return None
    if any(weekday < 0 or weekday >= WEEKDAY_COUNT for weekday in weekdays):
        raise ValueError("weekdays must be indexes from 0 (Monday) to 6 (Sunday)")
    return mask_from_weekdays(weekdays)


def rule_from_repeat(
    repeat: RepeatRuleInput | dict[str, Any], *, start_date: date
) -> RecurrenceRule:
    """The core rule for a wire repeat payload anchored at ``start_date``.

    ``start_date`` anchors the interval grid; callers that want "first rule date
    on or after the creation day" pass the creation day and then re-anchor on the
    returned first occurrence (the anchor is not forced to be a rule date).
    """
    parsed = parse_repeat(repeat)
    return RecurrenceRule(
        freq=parsed.freq,
        interval=parsed.interval,
        dow_mask=_mask_from_weekdays(parsed.weekdays),
        month_day=parsed.month_day,
        until=parsed.until,
        count=parsed.count,
        start_date=start_date,
    )


def anchored_rule_from_repeat(
    repeat: RepeatRuleInput | dict[str, Any], *, today: date
) -> tuple[RecurrenceRule, date]:
    """Validate a wire rule and return the rule re-anchored on its first occurrence.

    The task series deliberately differs from the Planner here: the first
    occurrence is the first plain rule date on or after the creation day (so
    "pay rent on the 1st" created on the 20th starts on the 1st), and that date
    becomes the anchor the interval grid steps from.
    """
    provisional = rule_from_repeat(repeat, start_date=today)
    validate_rule(provisional, today=today)
    first = next_occurrence(provisional, today)
    if first is None:
        raise ValueError("repeat rule has no occurrence on or after today")
    return (
        RecurrenceRule(
            freq=provisional.freq,
            interval=provisional.interval,
            dow_mask=provisional.dow_mask,
            month_day=provisional.month_day,
            until=provisional.until,
            count=provisional.count,
            start_date=first,
        ),
        first,
    )


def series_rule(series: TaskSeries) -> RecurrenceRule:
    """The stored core rule for an anchor."""
    return RecurrenceRule(
        freq=series.freq,
        interval=series.interval,
        dow_mask=series.dow_mask,
        month_day=series.month_day,
        until=series.until,
        count=series.count,
        start_date=series.start_date,
    )


def repeat_payload(series: TaskSeries | None) -> dict[str, Any] | None:
    """The read contract's ``repeat`` value, or None for a one-off/stopped series.

    A stopped series (``ended_at`` set) reads as no repeat: its already-created
    rows stay ordinary tasks, and only the rows' ``series_id`` remains as
    provenance (which the ``recurring`` filter matches). A quota echo carries
    ``cadence``/``period``/``target_count`` instead of a weekday mask: the quota
    names no day, so ``weekdays`` is empty and must never be rendered as a rule.
    """
    if series is None or series.ended_at is not None:
        return None
    if is_quota_series(series):
        return {
            "cadence": CADENCE_QUOTA,
            "period": series.period or PERIOD_WEEK,
            "target_count": series.target_count,
            "freq": series.freq,
            "interval": series.interval,
            "weekdays": [],
            "month_day": None,
            "until": series.until,
            "count": series.count,
            "start_date": series.start_date,
        }
    return {
        "cadence": CADENCE_DATE_SET,
        "period": None,
        "target_count": None,
        "freq": series.freq,
        "interval": series.interval,
        "weekdays": weekdays_from_mask(series.dow_mask),
        "month_day": series.month_day,
        "until": series.until,
        "count": series.count,
        "start_date": series.start_date,
    }


def repeat_label(series: TaskSeries | None) -> str | None:
    """The read contract's human ``repeat_label``, or None."""
    if series is None or series.ended_at is not None:
        return None
    if is_quota_series(series):
        return quota_label(series.target_count or 1, series.period or PERIOD_WEEK)
    return cadence_label(series_rule(series))


def quota_fields_from_repeat(repeat: RepeatRuleInput | dict[str, Any]) -> tuple[str, int]:
    """Validate a quota wire payload; returns ``(period, target_count)``."""
    parsed = parse_repeat(repeat)
    if parsed.weekdays or parsed.month_day is not None:
        raise ValueError(
            "a quota repeat has no weekdays or month_day; send cadence='quota' "
            "with period and target_count instead"
        )
    return validate_quota(
        cadence=CADENCE_QUOTA, period=parsed.period, target_count=parsed.target_count
    )


__all__ = [
    "anchored_rule_from_repeat",
    "parse_repeat",
    "repeat_label",
    "repeat_payload",
    "rule_from_repeat",
    "series_rule",
]
