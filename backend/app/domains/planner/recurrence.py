"""Recurrence rules and lazy series materialization.

Occurrences are ordinary ``time_blocks`` rows linked back to a ``slot_series``.
The pure rule math (weekday masks, occurrence dates, next occurrence, validation
and the cadence label) lives once in ``app.core.recurrence``; this module keeps
the planner-shaped adapters over it plus the materializer that turns a series
into rows on demand. Reads call the materializer before listing a day so the grid
and the next day's reminders always exist.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import recurrence as core_recurrence
from app.core.recurrence import FREQUENCIES, RecurrenceRule
from app.core.time import user_tz
from app.domains.planner.models import DELETED_STATUS, SlotSeries, TimeBlock

logger = logging.getLogger(__name__)

MATERIALIZATION_CAP_DAYS = 366

# The shared rule math is re-exported so callers have one import for it; the
# Planner-shaped adapters below only add the shipped start-date and label forms.
mask_from_weekdays = core_recurrence.mask_from_weekdays
weekdays_from_mask = core_recurrence.weekdays_from_mask
next_occurrence = core_recurrence.next_occurrence
validate_rule = core_recurrence.validate_rule

__all__ = [
    "MATERIALIZATION_CAP_DAYS",
    "RecurrenceRule",
    "cadence_label",
    "ensure_series_materialized",
    "mask_from_weekdays",
    "next_occurrence",
    "occurrence_dates",
    "validate_rule",
    "weekdays_from_mask",
]


def cadence_label(series: SlotSeries) -> str:
    """A short human label for a series' rule, e.g. ``Mon, Wed, Fri``.

    The shared label omits weekday detail on interval forms (``Every 2 weeks``);
    the Planner has always appended it, so that shipped form is kept here.
    """
    rule = RecurrenceRule(
        freq=series.freq,
        interval=series.interval,
        dow_mask=series.dow_mask,
        month_day=series.month_day,
    )
    if series.freq == "weekly" and max(1, series.interval) > 1:
        summary = core_recurrence.weekday_summary(series.dow_mask)
        return f"Every {max(1, series.interval)} weeks · {summary}"
    return core_recurrence.cadence_label(rule)


def occurrence_dates(
    *,
    freq: str,
    interval: int,
    dow_mask: str | None,
    month_day: int | None,
    start_date: date,
    end_date: date | None,
    count: int | None,
    through: date,
) -> list[date]:
    """Every occurrence date in ``[start_date, through]`` for a series rule.

    The shared math yields the plain rule dates; the Planner keeps RFC 5545's
    "start date is always the first occurrence" around it (a Wednesday slot
    repeating Mon/Fri still occurs on its Wednesday start). ``end_date``
    (inclusive) and ``count`` both bound the rule.
    """
    # A rule the shared math does not generate from produces nothing at all; the
    # start-date rule only applies to a rule that actually produces dates.
    if freq not in FREQUENCIES or (freq == "monthly" and month_day is None):
        return []
    rule = RecurrenceRule(
        freq=freq,
        interval=interval,
        dow_mask=dow_mask,
        month_day=month_day,
        until=end_date,
        count=count,
        start_date=start_date,
    )
    dates = core_recurrence.occurrence_dates(rule, through)
    window_end = through
    if end_date is not None and end_date < window_end:
        window_end = end_date
    if start_date <= window_end and start_date not in dates:
        dates.append(start_date)
        dates.sort()
    if count is not None:
        dates = dates[: max(0, count)]
    return dates


def _naive_utc(value: datetime) -> datetime:
    return value if value.tzinfo is None else value.astimezone(UTC).replace(tzinfo=None)


async def _existing_occurrences(
    db: AsyncSession, series: SlotSeries, dates: list[date], tz
) -> tuple[set[datetime], set[date]]:
    """The series' starts already in the window, and the local days the owner deleted.

    Every row counts as existing whatever its status, so a cancelled or deleted
    occurrence is never materialized again at the same start. A deleted
    occurrence also keeps its whole local day empty (ADR-0064): when the
    series' time later changes, the day the owner deleted stays deleted instead
    of coming back at the new time.
    """
    first = datetime.combine(min(dates), time(0, 0, 0), tzinfo=tz).astimezone(UTC)
    last = datetime.combine(max(dates) + timedelta(days=1), time(0, 0, 0), tzinfo=tz).astimezone(
        UTC
    )
    result = await db.execute(
        select(TimeBlock.starts_at, TimeBlock.status).where(
            TimeBlock.series_id == series.id,
            TimeBlock.starts_at >= first,
            TimeBlock.starts_at < last,
        )
    )
    starts: set[datetime] = set()
    deleted_days: set[date] = set()
    for starts_at, status in result.all():
        starts.add(_naive_utc(starts_at))
        if status == DELETED_STATUS:
            deleted_days.add(_naive_utc(starts_at).replace(tzinfo=UTC).astimezone(tz).date())
    return starts, deleted_days


async def _materialize_dates(
    db: AsyncSession, user_id: str, series: SlotSeries, dates: list[date]
) -> int:
    if not dates:
        return 0
    from app.domains.planner.service import sync_slot_notifications

    tz = await user_tz(db, user_id)
    existing, deleted_days = await _existing_occurrences(db, series, dates, tz)
    created = 0
    for day in dates:
        starts_at = datetime.combine(day, series.start_time, tzinfo=tz).astimezone(UTC)
        if _naive_utc(starts_at) in existing or day in deleted_days:
            continue
        block = TimeBlock(
            id=str(uuid.uuid4()),
            user_id=user_id,
            series_id=series.id,
            title=series.title,
            block_type=series.block_type,
            life_area=series.life_area,
            source=series.source,
            effort_category=series.effort_category,
            notes=series.notes,
            goal_id=series.goal_id,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(minutes=series.duration_minutes),
            status="planned",
        )
        try:
            async with db.begin_nested():
                db.add(block)
                await db.flush()
        except IntegrityError:
            db.expunge(block)
            continue
        await sync_slot_notifications(db, block)
        existing.add(_naive_utc(starts_at))
        created += 1
    return created


async def ensure_series_materialized(db: AsyncSession, user_id: str, through: date) -> int:
    """Materialize active series occurrence dates in ``(watermark, through]``.

    Capped to 366 days per call so a runaway open-ended rule can never flood the
    table in one read; the ``materialized_through`` watermark resumes next call.
    Returns the number of rows created.
    """
    result = await db.execute(select(SlotSeries).where(SlotSeries.user_id == user_id))
    total = 0
    for series in result.scalars().all():
        if series.start_date > through:
            continue
        watermark = series.materialized_through
        if watermark is not None:
            effective_start = watermark
        else:
            effective_start = series.start_date - timedelta(days=1)
        if through <= effective_start:
            continue
        window_through = through
        if (window_through - effective_start).days > MATERIALIZATION_CAP_DAYS:
            window_through = effective_start + timedelta(days=MATERIALIZATION_CAP_DAYS)
        dates = occurrence_dates(
            freq=series.freq,
            interval=series.interval,
            dow_mask=series.dow_mask,
            month_day=series.month_day,
            start_date=series.start_date,
            end_date=series.end_date,
            count=series.count,
            through=window_through,
        )
        dates = [day for day in dates if day > effective_start]
        total += await _materialize_dates(db, user_id, series, dates)
        series.materialized_through = window_through
    await db.flush()
    return total
