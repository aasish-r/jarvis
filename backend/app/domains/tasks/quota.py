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

#: A quota's period. v1 ships the Monday-anchored local week, the same anchor the
#: commitment read uses; month periods need a month span helper and are deferred.
PERIOD_WEEK = "week"
PERIODS: tuple[str, ...] = (PERIOD_WEEK,)

#: Target bounds accepted from the wire (a week cannot hold more than 7 days).
MIN_TARGET = 1
MAX_WEEKLY_TARGET = 7


def series_cadence(series: TaskSeries | None) -> str:
    """The anchor's cadence, tolerant of a not-yet-loaded/NULL legacy row."""
    if series is None:
        return CADENCE_DATE_SET
    return series.cadence or CADENCE_DATE_SET


def is_quota_series(series: TaskSeries | None) -> bool:
    """True when this anchor is a quota rather than a date-set rule."""
    return series_cadence(series) == CADENCE_QUOTA


def quota_period_span(day: date, period: str | None = PERIOD_WEEK) -> tuple[date, date]:
    """The half-open local date span ``[start, end)`` of the period containing ``day``."""
    if period in (None, PERIOD_WEEK):
        return week_span(day)
    raise ValueError(f"unsupported quota period '{period}'")


def quota_label(target: int, period: str | None = PERIOD_WEEK) -> str:
    """The cadence label, e.g. ``3 times a week`` (never a count in the title)."""
    if period in (None, PERIOD_WEEK):
        unit = "week"
    else:
        raise ValueError(f"unsupported quota period '{period}'")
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
        ``4 done this week``.
        """
        if self.period != PERIOD_WEEK:
            raise ValueError(f"unsupported quota period '{self.period}'")
        if self.done > self.target:
            return f"{self.done} done this week"
        if self.done == self.target:
            return f"{self.done} of {self.target} this week"
        return f"{self.done} of {self.target} this week · {self.remaining} left"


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
    period_start, period_end = quota_period_span(day)
    conditions = [
        TaskSeries.user_id == user_id,
        TaskSeries.cadence == CADENCE_QUOTA,
        TaskSeries.ended_at.is_(None),
        TaskSeries.start_date < period_end,
    ]
    if series_ids is not None:
        conditions.append(TaskSeries.id.in_(series_ids))
    result = await db.execute(
        select(TaskSeries)
        .where(*conditions)
        .order_by(TaskSeries.created_at.asc(), TaskSeries.id.asc())
    )
    series_list = list(result.scalars().all())
    if not series_list:
        return []

    by_series: dict[str, list[Task]] = {series.id: [] for series in series_list}
    windows: dict[str, tuple[date, date]] = {}
    for series in series_list:
        windows[series.id] = quota_period_span(day, series.period)
    starts = {start for start, _ in windows.values()}
    ends = {end for _, end in windows.values()}
    # Every quota window shares the same week anchor today, but the query stays
    # general: it bounds by the whole set and filters per series in Python.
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
            done=len(rows),
            period=series.period or PERIOD_WEEK,
            period_start=start,
            period_end=end,
            done_dates=done_dates,
        )
        if include_met or not status.met:
            statuses.append(status)
    return statuses


def validate_quota(
    *, cadence: str, period: str | None, target_count: int | None
) -> tuple[str | None, int | None]:
    """Validate a quota's wire fields; returns ``(period, target_count)`` normalized."""
    if cadence != CADENCE_QUOTA:
        return None, None
    if period is None:
        period = PERIOD_WEEK
    if period not in PERIODS:
        raise ValueError(f"quota period must be one of {', '.join(PERIODS)}")
    if target_count is None:
        raise ValueError("a quota repeat needs target_count (how many times per period)")
    if target_count < MIN_TARGET or target_count > MAX_WEEKLY_TARGET:
        raise ValueError(
            f"target_count must be between {MIN_TARGET} and {MAX_WEEKLY_TARGET} for a weekly quota"
        )
    return period, target_count


__all__ = [
    "CADENCE_DATE_SET",
    "CADENCE_QUOTA",
    "MAX_WEEKLY_TARGET",
    "MIN_TARGET",
    "PERIODS",
    "PERIOD_WEEK",
    "QuotaStatus",
    "is_quota_series",
    "quota_label",
    "quota_period_span",
    "quota_statuses",
    "series_cadence",
    "target_snapshot",
    "validate_quota",
]
