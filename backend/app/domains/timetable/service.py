"""Timetable service: the declared weekly structure and the free-block read.

The v1 flow is: seed a first draft from #194's sleep inference, let the user
correct the whole set once (per-weekday windows), then answer "when is the user
free" from the declared layer minus the cached calendar minus already-committed
planner blocks.

An **exception** (#196) is a dated range on which that declared structure does
not apply. It removes the declared windows for the affected local days — all
four kinds do, because "holiday", "travel", "sick" and "other" all mean "the
week I chose is not this week" — while the calendar still counts as busy. A
holiday makes free time *larger*, never fabricated.

Free blocks never guess. A day is ``ok`` only when declared windows exist *and*
the calendar cache knows that day; any other calendar state (stale, unknown,
disconnected, reauth) returns no free intervals, because an offer may only name
a time this arithmetic can promise (#169, #197).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import user_tz
from app.domains.gcal.busy import BusyDayStatus
from app.domains.gcal.service import read_busy_for_day
from app.domains.planner.service import list_slots_for_day
from app.domains.sleep.service import read_sleep_inference
from app.domains.timetable import schedule
from app.domains.timetable.models import RoutineWindow, TimetableException
from app.domains.timetable.schemas import RoutineWindowIn

TimetableStatus = Literal["not_configured", "draft_from_inference", "declared"]
SeedReason = Literal["seeded", "already_configured", "no_inference"]

# Planner blocks that already claim time. Completed/missed blocks are in the
# past; cancelled is gone; only these two describe committed future/focused time.
_COMMITTED_BLOCK_STATUSES = frozenset({"planned", "in_progress"})


@dataclass(frozen=True)
class TimetableView:
    status: TimetableStatus
    windows: tuple[RoutineWindow, ...]


@dataclass(frozen=True)
class SeedResult:
    seeded: bool
    reason: SeedReason
    timetable: TimetableView


@dataclass(frozen=True)
class DeclaredSleepWindow:
    """One declared ``sleep`` window in the plain shape a sleep read compares against.

    Minutes are local minutes from midnight; ``wake_minutes`` may be smaller
    than ``bed_minutes`` when the window crosses midnight. The sleep domain
    consumes this duck-typed (it defines the matching ``Protocol``) so the
    ``sleep -> timetable`` import edge never has to exist (#198).
    """

    weekdays: tuple[int, ...]
    bed_minutes: int
    wake_minutes: int


@dataclass(frozen=True)
class FreeBlock:
    starts_at: datetime
    ends_at: datetime
    minutes: int


@dataclass(frozen=True)
class FreeDay:
    local_date: date
    status: schedule.FreeDayStatus
    calendar_status: str
    free: tuple[FreeBlock, ...]
    declared_minutes: int
    busy_minutes: int
    exception: str | None = None


@dataclass(frozen=True)
class FreeBlocks:
    timezone: str
    min_block_minutes: int
    days: tuple[FreeDay, ...]


# --- Windows -----------------------------------------------------------------


async def _windows(db: AsyncSession, user_id: str) -> list[RoutineWindow]:
    result = await db.execute(
        select(RoutineWindow)
        .where(RoutineWindow.user_id == user_id)
        .order_by(RoutineWindow.kind, RoutineWindow.start_time, RoutineWindow.weekdays)
    )
    return list(result.scalars().all())


def _view(rows: Sequence[RoutineWindow]) -> TimetableView:
    if not rows:
        return TimetableView(status="not_configured", windows=())
    declared = any(row.source == schedule.WindowSource.declared for row in rows)
    return TimetableView(
        status="declared" if declared else "draft_from_inference",
        windows=tuple(rows),
    )


def _spec(row: RoutineWindow) -> schedule.WindowSpec:
    return schedule.WindowSpec(
        kind=row.kind,
        weekdays=row.weekdays,
        start_time=row.start_time,
        duration_minutes=row.duration_minutes,
    )


async def get_timetable(db: AsyncSession, user_id: str) -> TimetableView:
    """The user's current windows (declared, or the seeded draft)."""
    return _view(await _windows(db, user_id))


async def seed_timetable(db: AsyncSession, user_id: str) -> SeedResult:
    """Seed the first draft from #194's usual sleep window. Idempotent.

    Only sleep can be inferred today, so only sleep is seeded; work/focus/life/
    play are entered in the correction pass. With no signal-eligible sleep
    evidence nothing is created — a draft is never fabricated.
    """
    existing = await _windows(db, user_id)
    if existing:
        return SeedResult(seeded=False, reason="already_configured", timetable=_view(existing))

    inference = await read_sleep_inference(db, user_id)
    usual = inference.usual_window
    if usual is None or not 1 <= usual.typical_duration_minutes <= schedule.MINUTES_PER_DAY:
        return SeedResult(seeded=False, reason="no_inference", timetable=_view(()))

    db.add(
        RoutineWindow(
            user_id=user_id,
            kind=schedule.WindowKind.sleep,
            source=schedule.WindowSource.inferred,
            weekdays=schedule.ALL_WEEKDAYS_MASK,
            start_time=usual.bed_time,
            duration_minutes=usual.typical_duration_minutes,
        )
    )
    await db.flush()
    write_effect(EffectResource.timetable)
    return SeedResult(seeded=True, reason="seeded", timetable=_view(await _windows(db, user_id)))


async def replace_timetable(
    db: AsyncSession, user_id: str, windows: Sequence[RoutineWindowIn]
) -> TimetableView:
    """The correction pass: replace the whole declared set atomically.

    Raises ``ValueError`` for an incoherent structure (overlaps, bad kinds,
    duration bounds); the router maps that to a 422 and nothing is written.
    """
    specs = [
        schedule.WindowSpec(
            kind=window.kind,
            weekdays=schedule.mask_from_weekdays(window.weekdays),
            start_time=window.start_time,
            duration_minutes=window.duration_minutes,
        )
        for window in windows
    ]
    schedule.validate_windows(specs)
    await db.execute(delete(RoutineWindow).where(RoutineWindow.user_id == user_id))
    db.add_all(
        [
            RoutineWindow(
                user_id=user_id,
                kind=spec.kind,
                source=schedule.WindowSource.declared,
                weekdays=spec.weekdays,
                start_time=spec.start_time,
                duration_minutes=spec.duration_minutes,
            )
            for spec in specs
        ]
    )
    await db.flush()
    write_effect(EffectResource.timetable)
    return _view(await _windows(db, user_id))


async def declared_sleep_windows(db: AsyncSession, user_id: str) -> tuple[DeclaredSleepWindow, ...]:
    """The user's declared sleep windows in the plain shape the sleep read compares.

    Only ``source=declared`` rows count: the inferred draft is not the user's
    choice, and a sleep-deviation pattern must never be measured against a
    structure the system inferred from the same evidence (#198).
    """
    rows = await _windows(db, user_id)
    return tuple(
        DeclaredSleepWindow(
            weekdays=schedule.weekdays_from_mask(row.weekdays),
            bed_minutes=row.start_time.hour * 60 + row.start_time.minute,
            wake_minutes=(row.start_time.hour * 60 + row.start_time.minute + row.duration_minutes)
            % schedule.MINUTES_PER_DAY,
        )
        for row in rows
        if row.source == schedule.WindowSource.declared and row.kind == schedule.WindowKind.sleep
    )


# --- Exceptions --------------------------------------------------------------


async def _exceptions(
    db: AsyncSession, user_id: str, *, on: date | None = None
) -> list[TimetableException]:
    query = select(TimetableException).where(TimetableException.user_id == user_id)
    if on is not None:
        query = query.where(
            TimetableException.starts_on <= on,
            TimetableException.ends_on >= on,
        )
    result = await db.execute(query.order_by(TimetableException.starts_on))
    return list(result.scalars().all())


async def list_exceptions(
    db: AsyncSession, user_id: str, on: date | None = None
) -> list[TimetableException]:
    """The user's dated exceptions, optionally only those covering ``on``.

    A range is always returned whole, never clipped to the requested day: the
    caller needs to know the excursion, not one of its days.
    """
    return await _exceptions(db, user_id, on=on)


async def get_exception(db: AsyncSession, user_id: str, exception_id: str) -> TimetableException:
    """One exception, owner-scoped; ``LookupError`` when it does not exist."""
    result = await db.execute(
        select(TimetableException).where(
            TimetableException.id == exception_id,
            TimetableException.user_id == user_id,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise LookupError("Timetable exception not found")
    return row


async def _validate_exception(
    db: AsyncSession,
    user_id: str,
    *,
    starts_on: date,
    ends_on: date,
    kind: str,
    exclude_id: str | None = None,
) -> None:
    """Reject an invalid or overlapping range before anything is written.

    Overlap is refused rather than merged: two exceptions on one day would leave
    "which note is this day?" ambiguous, and the user can always edit the range.
    """
    schedule.validate_exception_range(starts_on, ends_on, kind)
    for existing in await _exceptions(db, user_id):
        if existing.id == exclude_id:
            continue
        if schedule.ranges_overlap(starts_on, ends_on, existing.starts_on, existing.ends_on):
            raise ValueError(
                "an exception already covers part of this range; edit that one instead"
            )


async def add_exception(
    db: AsyncSession,
    user_id: str,
    *,
    starts_on: date,
    ends_on: date,
    kind: str,
    note: str | None = None,
) -> TimetableException:
    """Record a dated range where the declared weekly structure does not apply."""
    await _validate_exception(db, user_id, starts_on=starts_on, ends_on=ends_on, kind=kind)
    row = TimetableException(
        user_id=user_id,
        starts_on=starts_on,
        ends_on=ends_on,
        kind=kind,
        note=note,
    )
    db.add(row)
    await db.flush()
    write_effect(EffectResource.timetable)
    return row


async def update_exception(
    db: AsyncSession,
    user_id: str,
    exception_id: str,
    changes: Mapping[str, Any],
) -> TimetableException:
    """Patch one exception; the merged range is re-validated as a whole."""
    row = await get_exception(db, user_id, exception_id)
    merged_start = changes.get("starts_on") or row.starts_on
    merged_end = changes.get("ends_on") or row.ends_on
    merged_kind = changes.get("kind") or row.kind
    await _validate_exception(
        db,
        user_id,
        starts_on=merged_start,
        ends_on=merged_end,
        kind=merged_kind,
        exclude_id=row.id,
    )
    row.starts_on = merged_start
    row.ends_on = merged_end
    row.kind = merged_kind
    if "note" in changes:
        row.note = changes["note"]
    await db.flush()
    write_effect(EffectResource.timetable)
    return row


async def delete_exception(db: AsyncSession, user_id: str, exception_id: str) -> None:
    """Remove an exception so the declared structure applies again."""
    row = await get_exception(db, user_id, exception_id)
    await db.delete(row)
    await db.flush()
    write_effect(EffectResource.timetable)


# --- Free blocks -------------------------------------------------------------


def _as_aware_utc(value: datetime) -> datetime:
    """Stored planner instants are naive UTC; a stored aware value is kept."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _committed_interval(
    block, day_start: datetime, day_end: datetime
) -> schedule.FreeInterval | None:
    if block.ends_at is None:
        return None
    start = max(_as_aware_utc(block.starts_at), day_start)
    end = min(_as_aware_utc(block.ends_at), day_end)
    if end <= start:
        return None
    return schedule.FreeInterval(start, end)


async def free_blocks(
    db: AsyncSession,
    user_id: str,
    start: date,
    *,
    days: int = schedule.DEFAULT_FREE_DAYS,
) -> FreeBlocks:
    """Free intervals per local day, from declared structure only.

    Busy = declared windows (incl. cross-midnight spill) + cached calendar busy
    + committed planner blocks. On an exception day the declared windows are
    dropped entirely (the calendar and committed blocks still count). The
    calendar leg must be fresh for a day to be ``ok``; otherwise the day reports
    why it is unknown and returns no free time.
    """
    if not 1 <= days <= schedule.MAX_FREE_DAYS:
        raise ValueError(f"free-block range must be 1..{schedule.MAX_FREE_DAYS} days")
    tz = await user_tz(db, user_id)
    rows = await _windows(db, user_id)
    declared_specs = [_spec(row) for row in rows if row.source == schedule.WindowSource.declared]
    exceptions = await _exceptions(db, user_id)
    out: list[FreeDay] = []
    for offset in range(days):
        local_date = start + timedelta(days=offset)
        out.append(
            await _free_day(
                db,
                user_id,
                local_date,
                tz,
                declared_specs,
                _exception_covering(exceptions, local_date),
            )
        )
    return FreeBlocks(
        timezone=str(tz),
        min_block_minutes=schedule.MIN_FREE_BLOCK_MINUTES,
        days=tuple(out),
    )


def _exception_covering(
    exceptions: Sequence[TimetableException], local_date: date
) -> TimetableException | None:
    for exception in exceptions:
        if exception.starts_on <= local_date <= exception.ends_on:
            return exception
    return None


async def _free_day(
    db: AsyncSession,
    user_id: str,
    local_date: date,
    tz: ZoneInfo,
    declared_specs: Sequence[schedule.WindowSpec],
    exception: TimetableException | None = None,
) -> FreeDay:
    day_start, day_end = schedule.local_day_bounds_utc(tz, local_date)
    # An exception means the declared structure does not apply on this day — the
    # whole day, including the previous day's cross-midnight spill into it.
    declared_busy = (
        []
        if exception is not None
        else schedule.declared_busy_intervals(declared_specs, local_date, tz)
    )
    declared_minutes = sum(interval.minutes for interval in schedule.merge_intervals(declared_busy))

    busy: list[schedule.FreeInterval] = list(declared_busy)
    calendar = await read_busy_for_day(db, user_id, local_date)
    if calendar.status is BusyDayStatus.ok:
        busy.extend(
            schedule.FreeInterval(
                interval.starts_at.astimezone(UTC),
                interval.ends_at.astimezone(UTC),
            )
            for interval in calendar.intervals
        )
    for block in await list_slots_for_day(db, user_id, local_date):
        if block.status not in _COMMITTED_BLOCK_STATUSES:
            continue
        interval = _committed_interval(block, day_start, day_end)
        if interval is not None:
            busy.append(interval)
    merged_busy = schedule.merge_intervals(busy)

    if not declared_specs:
        status: schedule.FreeDayStatus = "not_configured"
        free: tuple[FreeBlock, ...] = ()
    elif calendar.status is not BusyDayStatus.ok:
        status = "calendar_stale" if calendar.status is BusyDayStatus.stale else "calendar_unknown"
        free = ()
    else:
        status = "ok"
        free = tuple(
            FreeBlock(
                starts_at=interval.starts_at.astimezone(tz),
                ends_at=interval.ends_at.astimezone(tz),
                minutes=interval.minutes,
            )
            for interval in schedule.free_intervals(day_start, day_end, merged_busy)
        )

    return FreeDay(
        local_date=local_date,
        status=status,
        calendar_status=str(calendar.status),
        free=free,
        declared_minutes=declared_minutes,
        busy_minutes=sum(interval.minutes for interval in merged_busy),
        exception=exception.kind if exception is not None else None,
    )


async def has_committed_block_overlap(
    db: AsyncSession,
    user_id: str,
    local_date: date,
    starts_at: datetime,
    ends_at: datetime,
) -> bool:
    """Whether a planner block the user committed to already claims this interval.

    ``free_blocks`` already subtracts committed blocks, so this is a defensive
    second read for callers that *offer* time (#197): an offer must never name an
    interval the planner has claimed, even if the two reads disagree.
    """
    for block in await list_slots_for_day(db, user_id, local_date):
        if block.status not in _COMMITTED_BLOCK_STATUSES or block.ends_at is None:
            continue
        if _as_aware_utc(block.starts_at) < ends_at and starts_at < _as_aware_utc(block.ends_at):
            return True
    return False


__all__ = [
    "DeclaredSleepWindow",
    "FreeBlock",
    "FreeBlocks",
    "FreeDay",
    "SeedResult",
    "TimetableStatus",
    "TimetableView",
    "add_exception",
    "declared_sleep_windows",
    "delete_exception",
    "free_blocks",
    "get_exception",
    "get_timetable",
    "has_committed_block_overlap",
    "list_exceptions",
    "replace_timetable",
    "seed_timetable",
    "update_exception",
]
