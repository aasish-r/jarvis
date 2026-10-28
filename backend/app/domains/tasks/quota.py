"""The quota cadence: "N times a week, any day" (#272).

A quota is a **cadence**, not a noun. It lives on the ordinary ``TaskSeries``
anchor (``cadence="quota"``, ``period="week"``, ``target_count=N``) and it names
no day: **no occurrence row is ever derived from it**. Each time the user logs
one, the completion is an ordinary ``Task`` row written on the day it happened,
so history, the board's crossed-off zone, the goal effort count and soft delete
all work without a second lifecycle. The row carries ``quota_target`` — the
target in force that day — so lowering or raising the target cannot rewrite a
past week's denominator.

Missed stays truthful for free: the only rows a quota writes are already
``done``, and the Missed rule only closes open occurrence rows, so a quota can
never be "Missed" for using different days (ADR-0038 is untouched).

Nothing here is stored beyond the anchor columns and the completion rows: the
period's done count, the remaining count and an unmet week are all derived.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import week_span
from app.domains.tasks.models import Task, TaskSeries

logger = logging.getLogger(__name__)

#: ``TaskSeries.cadence`` values. ``date_set`` is the default for every existing
#: series; ``quota`` means "N times per period, any day" and derives no dates.
CADENCE_DATE_SET = "date_set"
CADENCE_QUOTA = "quota"

#: A quota's period: the Monday-anchored local week (the commitment read's
#: anchor) or the calendar month in the user's local calendar. Both are derived
#: spans, never stored dates.
PERIOD_WEEK = "week"
PERIOD_MONTH = "month"
PERIODS: tuple[str, ...] = (PERIOD_WEEK, PERIOD_MONTH)

#: Target bounds accepted from the wire, per period: a week cannot hold more
#: than 7 days and a month cannot hold more than 31. ``MAX_WEEKLY_TARGET`` is
#: kept as the week's documented bound.
MIN_TARGET = 1
MAX_WEEKLY_TARGET = 7
MAX_MONTHLY_TARGET = 31
MAX_TARGET_BY_PERIOD: dict[str, int] = {
    PERIOD_WEEK: MAX_WEEKLY_TARGET,
    PERIOD_MONTH: MAX_MONTHLY_TARGET,
}


def series_cadence(series: TaskSeries | None) -> str:
    """The anchor's cadence, tolerant of a not-yet-loaded/NULL legacy row."""
    if series is None:
        return CADENCE_DATE_SET
    return series.cadence or CADENCE_DATE_SET


def is_quota_series(series: TaskSeries | None) -> bool:
    """True when this anchor is a quota rather than a date-set rule."""
    return series_cadence(series) == CADENCE_QUOTA


def period_unit(period: str | None = PERIOD_WEEK) -> str:
    """The singular unit a period reads as: ``week`` or ``month``."""
    normalized = period or PERIOD_WEEK
    if normalized not in PERIODS:
        raise ValueError(f"unsupported quota period '{period}'")
    return normalized


def next_month_start(day: date) -> date:
    """The first day of the calendar month after ``day``'s (pure, clock-free)."""
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


def quota_period_span(day: date, period: str | None = PERIOD_WEEK) -> tuple[date, date]:
    """The half-open local date span ``[start, end)`` of the period containing ``day``.

    A week is the Monday-anchored local week the commitment read uses (the shared
    ``core.time.week_span``); a month is the user-local calendar month. Both are
    derived from a local date and store nothing, so DST and travel stay correct.
    """
    if period_unit(period) == PERIOD_MONTH:
        return date(day.year, day.month, 1), next_month_start(day)
    return week_span(day)


def quota_label(target: int, period: str | None = PERIOD_WEEK) -> str:
    """The cadence label, e.g. ``3 times a week`` / ``3 times a month``."""
    unit = period_unit(period)
    return f"{target} time{'' if target == 1 else 's'} a {unit}"


@dataclass(frozen=True)
class QuotaStatus:
    """One period of one quota series: what the card, week line and commitment row read."""

    series_id: str
    title: str
    goal_id: str | None
    target: int
    done: int
    period: str
    period_start: date
    period_end: date
    done_dates: tuple[date, ...] = field(default_factory=tuple)

    @property
    def remaining(self) -> int:
        """How many more completions this period's target needs (never negative)."""
        return max(0, self.target - self.done)

    @property
    def met(self) -> bool:
        """True once the period's target is reached; the card then leaves the board."""
        return self.done >= self.target

    @property
    def label(self) -> str:
        """The cadence label, e.g. ``3 times a week``."""
        return quota_label(self.target, self.period)

    def as_card(self) -> dict[str, object]:
        """The board/week card payload for this period (one shape, one place)."""
        return {
            "series_id": self.series_id,
            "title": self.title,
            "goal_id": self.goal_id,
            "period": self.period,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "target_count": self.target,
            "done_count": self.done,
            "remaining": self.remaining,
            "met": self.met,
            "cadence_label": self.label,
            "progress_label": self.progress_label,
        }

    @property
    def progress_label(self) -> str:
        """The one honest progress line.

        ``2 of 3 this week · 1 left``; when the target is exceeded the ratio is
        never inverted (``4 of 3`` reads as a bug) — it states the act instead:
        ``4 done this week``. A monthly quota says ``this month``.
        """
        unit = period_unit(self.period)
        if self.done > self.target:
            return f"{self.done} done this {unit}"
        if self.done == self.target:
            return f"{self.done} of {self.target} this {unit}"
        return f"{self.done} of {self.target} this {unit} · {self.remaining} left"


def log_count(row: Task) -> int:
    """How many completions one log row records (legacy rows counted once).

    The per-day row is one row, and its ``quota_count`` is the number of sessions
    logged that day, so "twice today" is one row with count 2 and every counting
    read sums this instead of counting rows.
    """
    return row.quota_count or 1


def target_snapshot(rows: list[Task], current_target: int) -> int:
    """The target in force when the period was being kept.

    The first completion of the period snapshots the target; a period with no
    completion has nothing to snapshot, so it reads against the current target
    (the documented limitation of the snapshot design).
    """
    ordered = sorted(rows, key=lambda row: (row.scheduled_date or date.min, row.id))
    for row in ordered:
        if row.quota_target is not None:
            return row.quota_target
    return current_target


async def quota_statuses(
    db: AsyncSession,
    user_id: str,
    *,
    day: date,
    series_ids: list[str] | None = None,
    include_met: bool = True,
) -> list[QuotaStatus]:
    """Derive the period status for the user's active quota series.

    One series query and one grouped completion query; no Task row is ever
    synthesized for a plan. ``include_met=False`` is the board's "the card leaves
    once the period is met" rule; the week line asks for ``include_met=True``.
    """
    # The week view asks with the week's Monday, which can be before a quota
    # created mid-week; the quota is still part of that week, so the gate is
    # "started before this period ends", not "started on or before the day".
    series_list = await _live_quota_series(db, user_id, day=day, series_ids=series_ids)
    if not series_list:
        return []

    by_series: dict[str, list[Task]] = {series.id: [] for series in series_list}
    windows: dict[str, tuple[date, date]] = {}
    for series in series_list:
        windows[series.id] = quota_period_span(day, series.period)
    starts = {start for start, _ in windows.values()}
    ends = {end for _, end in windows.values()}
    # The windows can differ per series (weekly vs monthly), so the query bounds
    # by the whole set and the per-series filter below keeps each row in its own
    # period.
    rows_result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.series_id.in_(by_series.keys()),
            Task.status == "done",
            Task.deleted_at.is_(None),
            Task.scheduled_date >= min(starts),
            Task.scheduled_date < max(ends),
        )
    )
    for row in rows_result.scalars().all():
        start, end = windows[row.series_id]
        if row.scheduled_date is None or not (start <= row.scheduled_date < end):
            continue
        by_series[row.series_id].append(row)

    statuses: list[QuotaStatus] = []
    for series in series_list:
        start, end = windows[series.id]
        rows = by_series[series.id]
        target = target_snapshot(rows, series.target_count or MIN_TARGET)
        done_dates = tuple(sorted({row.scheduled_date for row in rows if row.scheduled_date}))
        status = QuotaStatus(
            series_id=series.id,
            title=series.title,
            goal_id=series.goal_id,
            target=target,
            done=sum(log_count(row) for row in rows),
            period=series.period or PERIOD_WEEK,
            period_start=start,
            period_end=end,
            done_dates=done_dates,
        )
        if include_met or not status.met:
            statuses.append(status)
    return statuses


async def _live_quota_series(
    db: AsyncSession, user_id: str, *, day: date, series_ids: list[str] | None = None
) -> list[TaskSeries]:
    """The user's quota anchors that belong to the period containing ``day``.

    A quota created mid-period is part of that period, so the gate is "started
    before this period ends" (per the series' own week/month period), not
    "started on or before the day".
    """
    conditions = [
        TaskSeries.user_id == user_id,
        TaskSeries.cadence == CADENCE_QUOTA,
        TaskSeries.ended_at.is_(None),
    ]
    if series_ids is not None:
        conditions.append(TaskSeries.id.in_(series_ids))
    result = await db.execute(
        select(TaskSeries)
        .where(*conditions)
        .order_by(TaskSeries.created_at.asc(), TaskSeries.id.asc())
    )
    live: list[TaskSeries] = []
    for series in result.scalars().all():
        _, period_end = quota_period_span(day, series.period)
        if series.start_date < period_end:
            live.append(series)
    return live


def validate_quota(
    *, cadence: str, period: str | None, target_count: int | None
) -> tuple[str | None, int | None]:
    """Validate a quota's wire fields; returns ``(period, target_count)`` normalized.

    The target bound depends on the period: a week cannot hold more than seven
    days, and a month cannot hold more than its 31. A monthly quota is still a
    cadence with no dates — the bound is a sanity check, not a plan.
    """
    if cadence != CADENCE_QUOTA:
        return None, None
    if period is None:
        period = PERIOD_WEEK
    if period not in PERIODS:
        raise ValueError(f"quota period must be one of {', '.join(PERIODS)}")
    if target_count is None:
        raise ValueError("a quota repeat needs target_count (how many times per period)")
    maximum = MAX_TARGET_BY_PERIOD[period]
    if target_count < MIN_TARGET or target_count > maximum:
        raise ValueError(
            f"target_count must be between {MIN_TARGET} and {maximum} for a {period}ly quota"
        )
    return period, target_count


__all__ = [
    "CADENCE_DATE_SET",
    "CADENCE_QUOTA",
    "MAX_MONTHLY_TARGET",
    "MAX_TARGET_BY_PERIOD",
    "MAX_WEEKLY_TARGET",
    "MIN_TARGET",
    "PERIODS",
    "PERIOD_MONTH",
    "PERIOD_WEEK",
    "QuotaStatus",
    "is_quota_series",
    "log_count",
    "next_month_start",
    "period_unit",
    "quota_label",
    "quota_period_span",
    "quota_statuses",
    "series_cadence",
    "target_snapshot",
    "validate_quota",
]
