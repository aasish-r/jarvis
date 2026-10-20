"""The declared-vs-inferred shape gap, exposed as a coaching observation (#195).

HANDOFF §14: declared minus inferred is plan fidelity at the level of the week's
*shape*, and it is a signal, not a score. v1 can only compare the **sleep**
shape, because that is the only inferred layer that exists (#194); desk time and
activity inference are a later layer, and focus/work shape gaps need them (or
calendar-collision analysis in #197).

This module has no coaching dependency: the coaching domain registers an adapter
over it on ``SIGNAL_READS`` (``coaching.reads``), so the domain import edge runs
``coaching -> timetable`` only and the pinned import graph stays acyclic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.sleep.service import read_sleep_inference
from app.domains.timetable import schedule
from app.domains.timetable.models import RoutineWindow

# The signal identity. Kind names are wire-stable: the signal-state row keys on
# (kind, ref_type, ref_id), so renaming this would reset its cooldown history.
SLEEP_GAP_KIND = "timetable.sleep_shape_gap"

# Provisional thresholds; #198 owns the sleep-deviation pattern threshold and
# may consolidate this observation into its own flow (recorded as an assumption).
MIN_GAP_NIGHTS = 4
MIN_DEVIATION_MINUTES = 45

SLEEP_GAP_QUESTION = (
    "Do you want to move your declared sleep window to match, or keep it as the plan?"
)


@dataclass(frozen=True)
class GapObservation:
    """A shape gap ready for the coaching layer to word as a ``Signal``."""

    kind: str
    statement: str
    question: str
    sample_size: int
    minimum: int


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


__all__ = [
    "MIN_DEVIATION_MINUTES",
    "MIN_GAP_NIGHTS",
    "SLEEP_GAP_KIND",
    "SLEEP_GAP_QUESTION",
    "GapObservation",
    "declared_vs_inferred_gap",
]
