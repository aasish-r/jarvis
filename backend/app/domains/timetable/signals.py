"""Timetable observations: the declared-vs-inferred gap and the free-block offer.

HANDOFF §14: declared minus inferred is plan fidelity at the level of the week's
*shape*, and it is a signal, not a score. v1 can only compare the **sleep**
shape, because that is the only inferred layer that exists (#194); desk time and
activity inference are a later layer, and focus/work shape gaps need them (or
calendar-collision analysis in #197).

The second observation is the free-block offer (#197): an interval the declared
arithmetic says is free, on a day whose calendar is fresh. It never infers a
window from the inferred layer and never names a time the arithmetic did not
return — a lie about free time is the one thing every plan offer depends on not
being.

This module has no coaching dependency: the coaching domain registers adapters
over it on ``SIGNAL_READS`` (``coaching.reads``), so the domain import edge runs
``coaching -> timetable`` only and the pinned import graph stays acyclic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today as user_today
from app.core.time import user_tz
from app.domains.sleep.service import read_sleep_inference
from app.domains.timetable import schedule, service
from app.domains.timetable.models import RoutineWindow

# The signal identity. Kind names are wire-stable: the signal-state row keys on
# (kind, ref_type, ref_id), so renaming this would reset its cooldown history.
SLEEP_GAP_KIND = "timetable.sleep_shape_gap"
FREE_BLOCK_KIND = "free_block_offer"

# Provisional thresholds; #198 owns the sleep-deviation pattern threshold and
# may consolidate this observation into its own flow (recorded as an assumption).
MIN_GAP_NIGHTS = 4
MIN_DEVIATION_MINUTES = 45

# A block shorter than this is not worth offering ("want to use it?" implies
# enough time to do something). The free read's own 10-minute floor stays
# lower, so a short gap is still visible in the day's arithmetic.
MIN_FREE_BLOCK_MINUTES = 60

# Two days: today (what is left of it) and tomorrow. A horizon longer than this
# turns the offer into a schedule proposal, which is not what #197 is for.
FREE_BLOCK_HORIZON_DAYS = 2

SLEEP_GAP_QUESTION = (
    "Do you want to move your declared sleep window to match, or keep it as the plan?"
)
FREE_BLOCK_QUESTION = "Want to use it, or leave it open?"


@dataclass(frozen=True)
class GapObservation:
    """A shape gap ready for the coaching layer to word as a ``Signal``."""

    kind: str
    statement: str
    question: str
    sample_size: int
    minimum: int


@dataclass(frozen=True)
class FreeBlockObservation:
    """One free interval ready for the coaching layer to word as a ``Signal``.

    ``ref_date`` is the local day the offer is **raised** on, not the day of the
    block (that date is on ``starts_at``): an offer about tomorrow is actionable
    today, and a signal whose ``due_at`` is in the future can never be selected.
    Keying the state row on the raise date also gives a fresh offer each day
    instead of one that sleeps through its 14-day cooldown.
    """

    kind: str
    statement: str
    question: str
    sample_size: int
    minimum: int
    ref_date: date
    starts_at: datetime
    ends_at: datetime


def _minutes_of_day(value: time) -> int:
    return value.hour * 60 + value.minute


def _fmt(minutes: int) -> str:
    minutes %= schedule.MINUTES_PER_DAY
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _circular_gap(first: int, second: int) -> int:
    difference = abs(first - second) % schedule.MINUTES_PER_DAY
    return min(difference, schedule.MINUTES_PER_DAY - difference)


async def declared_vs_inferred_gap(db: AsyncSession, user_id: str) -> GapObservation | None:
    """Compare the declared sleep window with the inferred usual one.

    ``None`` when there is nothing honest to say: no declared sleep window, no
    signal-eligible inferred window, fewer than ``MIN_GAP_NIGHTS`` grounded
    nights, or a deviation below ``MIN_DEVIATION_MINUTES``. The #194 read has
    already excluded phone-only/low-confidence nights from the usual window.
    """
    result = await db.execute(
        select(RoutineWindow)
        .where(
            RoutineWindow.user_id == user_id,
            RoutineWindow.kind == schedule.WindowKind.sleep,
            RoutineWindow.source == schedule.WindowSource.declared,
        )
        .order_by(RoutineWindow.start_time)
    )
    declared = list(result.scalars().all())
    if not declared:
        return None

    inference = await read_sleep_inference(db, user_id)
    usual = inference.usual_window
    if usual is None or usual.nights_used < MIN_GAP_NIGHTS:
        return None

    inferred_bed = _minutes_of_day(usual.bed_time)
    inferred_wake = _minutes_of_day(usual.wake_time)

    best: tuple[int, RoutineWindow, int, int] | None = None
    for window in declared:
        if not schedule.weekdays_from_mask(window.weekdays):
            continue
        declared_bed = _minutes_of_day(window.start_time)
        declared_wake = (declared_bed + window.duration_minutes) % schedule.MINUTES_PER_DAY
        deviation = max(
            _circular_gap(declared_bed, inferred_bed),
            _circular_gap(declared_wake, inferred_wake),
        )
        if best is None or deviation > best[0]:
            best = (deviation, window, declared_bed, declared_wake)
    if best is None or best[0] < MIN_DEVIATION_MINUTES:
        return None

    _, window, declared_bed, declared_wake = best
    statement = (
        f"Your timetable says sleep {_fmt(declared_bed)}–{_fmt(declared_wake)} on "
        f"{schedule.weekday_summary(window.weekdays)}, but over the last "
        f"{usual.nights_used} nights with usable sleep evidence you slept about "
        f"{_fmt(inferred_bed)}–{_fmt(inferred_wake)}."
    )
    return GapObservation(
        kind=SLEEP_GAP_KIND,
        statement=statement,
        question=SLEEP_GAP_QUESTION,
        sample_size=usual.nights_used,
        minimum=MIN_GAP_NIGHTS,
    )


# --- Free-block offer (#197) -------------------------------------------------


def _window_label(block: service.FreeBlock, tz: ZoneInfo) -> str:
    """The block in the user's local clock; midnight end reads as 24:00."""
    start = block.starts_at.astimezone(tz).strftime("%H:%M")
    end_local = block.ends_at.astimezone(tz)
    end = "24:00" if (end_local.hour, end_local.minute) == (0, 0) else end_local.strftime("%H:%M")
    return f"{start}–{end}"


def _day_label(local_date: date, today: date) -> str:
    """'Today' / 'Tomorrow', else a weekday and date so a two-day horizon stays clear."""
    delta = (local_date - today).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    return f"{schedule.weekday_label(local_date.weekday())} {local_date.day}"


async def free_block_offer(
    db: AsyncSession, user_id: str, *, today: date | None = None
) -> FreeBlockObservation | None:
    """The first offerable free interval in the next ``FREE_BLOCK_HORIZON_DAYS`` days.

    Only days whose calendar is ``ok`` are examined, and only intervals the
    declared arithmetic returned are considered: the offer is a fact about the
    timetable, never a guess about an unknown calendar. Committed planner blocks
    are already subtracted by ``service.free_blocks`` and re-checked here, and an
    interval that has already started is not offered ("use it" is not an offer
    about the past).
    """
    tz = await user_tz(db, user_id)
    start = today if today is not None else await user_today(db, user_id)
    result = await service.free_blocks(db, user_id, start, days=FREE_BLOCK_HORIZON_DAYS)
    examined = [day for day in result.days if day.status == "ok"]
    if not examined:
        return None

    now = datetime.now(UTC)
    for day in examined:
        for block in day.free:
            if block.minutes < MIN_FREE_BLOCK_MINUTES or block.starts_at <= now:
                continue
            if await service.has_committed_block_overlap(
                db, user_id, day.local_date, block.starts_at, block.ends_at
            ):
                continue
            return FreeBlockObservation(
                kind=FREE_BLOCK_KIND,
                statement=(
                    f"{_day_label(day.local_date, start)} is free {_window_label(block, tz)}."
                ),
                question=FREE_BLOCK_QUESTION,
                sample_size=len(examined),
                minimum=1,
                ref_date=start,
                starts_at=block.starts_at,
                ends_at=block.ends_at,
            )
    return None


__all__ = [
    "FREE_BLOCK_HORIZON_DAYS",
    "FREE_BLOCK_KIND",
    "FREE_BLOCK_QUESTION",
    "MIN_DEVIATION_MINUTES",
    "MIN_FREE_BLOCK_MINUTES",
    "MIN_GAP_NIGHTS",
    "SLEEP_GAP_KIND",
    "SLEEP_GAP_QUESTION",
    "FreeBlockObservation",
    "GapObservation",
    "declared_vs_inferred_gap",
    "free_block_offer",
]
