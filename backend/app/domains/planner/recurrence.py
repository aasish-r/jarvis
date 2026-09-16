"""Recurrence rules and lazy series materialization.

Occurrences are ordinary ``time_blocks`` rows linked back to a ``slot_series``.
This module owns the pure occurrence math and the materializer that turns a
series into rows on demand; reads call it before listing a day so the grid and
the next day's reminders always exist.
"""

from __future__ import annotations

import calendar
import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import _user_tz
from app.domains.planner.models import SlotSeries, TimeBlock

logger = logging.getLogger(__name__)

_WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_WEEKDAY_PRESET = [0, 1, 2, 3, 4]
_MASK_CHARS = "MTWTFSS"
MATERIALIZATION_CAP_DAYS = 366


def weekdays_from_mask(mask: str | None) -> list[int]:
    """The weekday indexes (0=Mon) a ``MTWTFSS`` mask turns on."""
    if not mask:
        return []
    return [index for index, char in enumerate(mask) if char != "-"]


def mask_from_weekdays(weekdays: list[int]) -> str:
    """The ``MTWTFSS`` mask for a set of weekday indexes (0=Mon)."""
    selected = set(weekdays)
    return "".join(_MASK_CHARS[index] if index in selected else "-" for index in range(7))


def _ordinal(value: int) -> str:
    suffix = "th" if 10 <= value % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


def cadence_label(series: SlotSeries) -> str:
    """A short human label for a series' rule, e.g. ``Mon, Wed, Fri``."""
    if series.freq == "daily":
        return "Daily" if series.interval == 1 else f"Every {series.interval} days"
    if series.freq == "weekly":
        weekdays = weekdays_from_mask(series.dow_mask)
        if weekdays == _WEEKDAY_PRESET:
            label = "Weekdays"
        else:
            label = ", ".join(_WEEKDAY_LABELS[day] for day in weekdays) or "Weekly"
        if series.interval > 1:
            return f"Every {series.interval} weeks · {label}"
        return label
    if series.freq == "monthly":
        if series.month_day is None:
            return "Monthly"
        if series.interval == 1:
            return f"Monthly on the {_ordinal(series.month_day)}"
        return f"Every {series.interval} months on the {_ordinal(series.month_day)}"
    return series.freq.title()


def _month_day_or_none(year: int, month: int, day: int) -> date | None:
    last = calendar.monthrange(year, month)[1]
    if day > last:
        return None
    return date(year, month, day)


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
    """Every occurrence date in ``[start_date, through]`` for a rule.

    ``end_date`` (inclusive) and ``count`` both bound the rule; months without a
    monthly ``month_day`` are skipped.
    """
    interval = max(1, interval)
    window_end = through
    if end_date is not None and end_date < window_end:
        window_end = end_date
    if window_end < start_date:
        return []

    dates: list[date] = []
    if freq == "daily":
        current = start_date
        while current <= window_end:
            dates.append(current)
            current += timedelta(days=interval)
    elif freq == "weekly":
        weekdays = weekdays_from_mask(dow_mask) or [start_date.weekday()]
        week_start = start_date - timedelta(days=start_date.weekday())
        while week_start <= window_end:
            for weekday in sorted(weekdays):
                candidate = week_start + timedelta(days=weekday)
                if start_date <= candidate <= window_end:
                    dates.append(candidate)
            week_start += timedelta(weeks=interval)
        dates.sort()
    elif freq == "monthly":
        if month_day is None:
            return []
        year, month = start_date.year, start_date.month
        while date(year, month, 1) <= window_end:
            candidate = _month_day_or_none(year, month, month_day)
            if candidate is not None and start_date <= candidate <= window_end:
                dates.append(candidate)
            month += interval
            while month > 12:
                month -= 12
                year += 1
        dates.sort()
    else:
        return []

    # RFC 5545: the start date is always the first occurrence, even when the
    # rule's weekday/day-of-month does not fall on it (e.g. a Wednesday slot
    # that repeats Mon/Fri). Without this the series has no occurrence on its
    # start date and creation fails.
    if start_date <= window_end and start_date not in dates:
        dates.append(start_date)
        dates.sort()

    if count is not None:
        dates = dates[: max(0, count)]
    return dates


def _naive_utc(value: datetime) -> datetime:
    return value if value.tzinfo is None else value.astimezone(UTC).replace(tzinfo=None)


async def _existing_starts(
    db: AsyncSession, series: SlotSeries, dates: list[date], tz
) -> set[datetime]:
    first = datetime.combine(min(dates), time(0, 0, 0), tzinfo=tz).astimezone(UTC)
    last = datetime.combine(max(dates) + timedelta(days=1), time(0, 0, 0), tzinfo=tz).astimezone(
        UTC
    )
    result = await db.execute(
        select(TimeBlock.starts_at).where(
            TimeBlock.series_id == series.id,
            TimeBlock.starts_at >= first,
            TimeBlock.starts_at < last,
        )
    )
    return {_naive_utc(row[0]) for row in result.all()}


async def _materialize_dates(
    db: AsyncSession, user_id: str, series: SlotSeries, dates: list[date]
) -> int:
    if not dates:
        return 0
    from app.domains.planner.service import sync_slot_notifications

    tz = await _user_tz(db, user_id)
    existing = await _existing_starts(db, series, dates, tz)
    created = 0
    for day in dates:
        starts_at = datetime.combine(day, series.start_time, tzinfo=tz).astimezone(UTC)
        if _naive_utc(starts_at) in existing:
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
