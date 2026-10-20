"""The sleep-deviation observation: inferred nights versus the declared window (#198).

The acceptance test for the sleep case has three parts: the coach must *notice*
the deviation, *chat* about the reason, and *adapt* the plan. This module owns
the first part only, deterministically — it compares the last five completed
local nights of inferred sleep against the ``sleep`` window the user declared in
their timetable and reports the pattern with its count and average shift. It
never states the inference chain (device, source, confidence): the user is told
what the nights did, not how the system knows.

Rules settled on #198:

- A night deviates when its inferred **start or end** is more than
  ``MIN_DEVIATION_MINUTES`` (60) from the declared window for that weekday.
- The pattern fires on at least ``MIN_DEV_NIGHTS`` (3) deviating nights inside
  the last ``WINDOW_NIGHTS`` (5), so two bad nights are never called a pattern
  (Ruling 3 — the count is always stated).
- Only ``signal_eligible`` nights count: #194 already excluded phone-only and
  low-confidence inference, and a manual correction is eligible by definition.
- No declared sleep window means no observation. The inferred layer is evidence,
  not the user's decision, so it can never be its own benchmark.

The declared windows arrive as an argument (``declared``) rather than being read
here: the timetable domain already reads this domain (it seeds from the sleep
inference), so importing the timetable back would close an import cycle. The
coaching adapter fetches them through ``timetable.service.declared_sleep_windows``
and passes them in; the ``DeclaredSleep`` protocol is the duck-typed seam.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.sleep.service import read_sleep_inference

# Wire-stable: the signal-state row keys on (kind, ref_type, ref_id).
SLEEP_DEVIATION_KIND = "sleep_deviation"

# Strictly more than an hour off, on either edge of the night.
MIN_DEVIATION_MINUTES = 60

# Three of five: two bad nights are an anecdote, three are a week's shape.
MIN_DEV_NIGHTS = 3
WINDOW_NIGHTS = 5

# Below this the average shift has no direction worth asserting ("some earlier,
# some later" is the honest wording instead).
DIRECTIONLESS_MINUTES = 15

SLEEP_DEVIATION_QUESTION = "What's been different?"

MINUTES_PER_DAY = 24 * 60


class DeclaredSleep(Protocol):
    """The declared ``sleep`` window shape the timetable service exposes.

    Minutes are local minutes from midnight; ``wake_minutes`` may be smaller than
    ``bed_minutes`` when the declared window crosses midnight.
    """

    weekdays: tuple[int, ...]
    bed_minutes: int
    wake_minutes: int


@dataclass(frozen=True)
class SleepDeviation:
    """A grounded sleep-deviation pattern, ready to be worded as a ``Signal``."""

    kind: str
    statement: str
    question: str
    sample_size: int
    minimum: int
    deviating_nights: int
    average_shift_minutes: int


def _minutes_of_day(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def _signed_shift(actual: int, declared: int) -> int:
    """Minutes ``actual`` sits after ``declared`` on a 24-hour clock (negative: before)."""
    difference = (actual - declared) % MINUTES_PER_DAY
    return difference - MINUTES_PER_DAY if difference > MINUTES_PER_DAY // 2 else difference


def _declared_for(declared: Sequence[DeclaredSleep], weekday: int) -> DeclaredSleep | None:
    """The declared sleep window covering a weekday (0=Mon); first match wins.

    Overlapping windows of one kind are rejected by the timetable correction
    pass, so "first match" is unambiguous in practice.
    """
    for window in declared:
        if weekday in window.weekdays:
            return window
    return None


def _format_shift(minutes: int) -> str:
    total = abs(minutes)
    hours, remainder = divmod(total, 60)
    if hours and remainder:
        return f"{hours}h{remainder:02d}m"
    if hours:
        return f"{hours}h"
    return f"{remainder}m"


async def sleep_deviation_observation(
    db: AsyncSession,
    user_id: str,
    *,
    today: date | None = None,
    declared: Sequence[DeclaredSleep] | None = None,
) -> SleepDeviation | None:
    """Compare the last five inferred nights with the declared sleep window.

    ``None`` when there is nothing honest to say: no declared sleep window, no
    signal-eligible night, fewer than ``MIN_DEV_NIGHTS`` comparable nights, or
    fewer than ``MIN_DEV_NIGHTS`` deviating ones. ``today`` is the turn's local
    date and only skips a night that is not complete yet; the night buckets come
    from the sleep inference read, which owns the clock rules.
    """
    if not declared:
        return None

    inference = await read_sleep_inference(db, user_id, days=WINDOW_NIGHTS)

    compared = 0
    start_shifts: list[int] = []
    end_shifts: list[int] = []
    for night in inference.nights:
        if today is not None and night.local_date > today:
            continue
        window = night.resolved
        if window is None or not window.signal_eligible:
            continue
        declared_window = _declared_for(declared, night.local_date.weekday())
        if declared_window is None:
            continue

        compared += 1
        start_shift = _signed_shift(_minutes_of_day(window.starts_at), declared_window.bed_minutes)
        end_shift = _signed_shift(_minutes_of_day(window.ends_at), declared_window.wake_minutes)
        if max(abs(start_shift), abs(end_shift)) <= MIN_DEVIATION_MINUTES:
            continue
        # The larger edge is what the user actually experienced; keeping the
        # other one too would let a small wake shift dilute a late night.
        if abs(start_shift) >= abs(end_shift):
            start_shifts.append(start_shift)
        else:
            end_shifts.append(end_shift)

    deviating = len(start_shifts) + len(end_shifts)
    if compared < MIN_DEV_NIGHTS or deviating < MIN_DEV_NIGHTS:
        return None

    average_start = _mean(start_shifts)
    average_end = _mean(end_shifts)
    if abs(average_start) >= abs(average_end):
        shift, verb = average_start, "started"
    else:
        shift, verb = average_end, "woke"
    shift = int(round(shift))
    amount = _format_shift(shift)

    if abs(shift) < DIRECTIONLESS_MINUTES:
        statement = (
            f"{deviating} of the last {compared} nights shifted about {amount} "
            "from your declared sleep window — some earlier, some later."
        )
    else:
        direction = "later than" if shift > 0 else "earlier than"
        statement = (
            f"{deviating} of the last {compared} nights {verb} about {amount} "
            f"{direction} your declared sleep window."
        )

    return SleepDeviation(
        kind=SLEEP_DEVIATION_KIND,
        statement=statement,
        question=SLEEP_DEVIATION_QUESTION,
        sample_size=compared,
        minimum=MIN_DEV_NIGHTS,
        deviating_nights=deviating,
        average_shift_minutes=shift,
    )


def _mean(values: Sequence[int]) -> float:
    return sum(values) / len(values) if values else 0.0


__all__ = [
    "DIRECTIONLESS_MINUTES",
    "MIN_DEVIATION_MINUTES",
    "MIN_DEV_NIGHTS",
    "SLEEP_DEVIATION_KIND",
    "SLEEP_DEVIATION_QUESTION",
    "WINDOW_NIGHTS",
    "DeclaredSleep",
    "SleepDeviation",
    "sleep_deviation_observation",
]
