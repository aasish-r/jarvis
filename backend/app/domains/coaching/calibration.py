"""Calibration (#193): the coach's own forecast error, stated honestly.

Ruling 1 and the design record's ``Forecast`` note say calibration is a
**diagnostic**, not a score: no target, no kept-rate, no grade. This module
answers one question for the coach — *how far off was what I predicted?* — for
two forecasts that already exist in the data:

1. **Task duration** (``task_duration_forecast``). The planned number is
   ``Task.estimated_minutes``. The measured number comes from the task's done
   ``TimeBlock`` rows (``starts_at`` → ``ends_at``): tasks store no measured
   minutes and no start instant, so the block is the only real measurement in
   the schema. A task needs **both** numbers to be a sample; a block linked to
   more than one task measures the block, not any one task, so it is excluded
   rather than split by guesswork. Multiple single-task done blocks are summed.
2. **Stated confidence** (``confidence_calibration``). The prediction is
   ``Commitment.confidence`` (1–5, nullable and only ever set when the user said
   it), the outcome is the terminal status. A sample without a real
   self-reported confidence is excluded — no inferred confidence, ever.

Wrongness is the issue's rule, not a tuned threshold:

- duration: the measured minutes are **more than 50%** above or below the
  estimate; exactly 50% either way is not wrong.
- confidence: 4–5 and the promise was *not* kept (moved or dropped), or 1–2 and
  it *was* kept. A 3 is never contradicted.

The confidence readout has no duration ratio, so ``median_actual_over_planned``
is ``None`` there — a zero or a sentinel would be a fabricated number. Empty
data returns ``sample_size=0`` and a ``None`` median, never a guess.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import day_bounds
from app.domains.coaching.models import Commitment
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.tasks.models import Task

#: Forecast names carried on the readout. Wire-stable.
TASK_DURATION_FORECAST = "task_duration"
COMMITMENT_CONFIDENCE_FORECAST = "commitment_confidence"

#: Exactly 50% either way is *not* wrong; the rule is "more than 50%".
DURATION_TOLERANCE = Fraction(1, 2)

#: A stated 4–5 predicts kept; a stated 1–2 predicts not kept; 3 is neutral.
CONFIDENCE_PREDICTS_KEPT_AT = 4
CONFIDENCE_PREDICTS_MISS_AT = 2
CONFIDENCE_MIN = 1
CONFIDENCE_MAX = 5

TERMINAL_STATUSES: tuple[str, ...] = ("kept", "moved", "dropped")
KEPT_STATUS = "kept"

TASK_DURATION_DEFINITION = (
    "A task duration forecast is wrong when the measured duration is more than 50% "
    "longer, or more than 50% shorter, than the estimated minutes; exactly 50% either "
    "way is not wrong. Measured minutes come from the task's done time blocks; a task "
    "needs both an estimate and exactly one measured block to be a sample."
)

CONFIDENCE_DEFINITION = (
    "A stated confidence is contradicted when it was 4 or 5 and the promise was not "
    "kept (moved or dropped), or 1 or 2 and the promise was kept. A stated 3 is never "
    "a contradiction. Only real, self-reported confidence counts: a promise without a "
    "stated confidence is not a sample."
)


@dataclass(frozen=True, slots=True)
class CalibrationSample:
    """One outcome the readout is computed from.

    Exactly one pair is populated, decided by the forecast: a task's
    ``planned_minutes``/``actual_minutes``, or a commitment's
    ``confidence``/``kept``. ``wrong`` is the issue's rule applied to that pair,
    so callers never re-derive it.
    """

    ref_type: str
    ref_id: str
    planned_minutes: int | None = None
    actual_minutes: int | None = None
    confidence: int | None = None
    kept: bool | None = None
    wrong: bool = False

    def __post_init__(self) -> None:
        duration_pair = self.planned_minutes is not None or self.actual_minutes is not None
        confidence_pair = self.confidence is not None or self.kept is not None
        if duration_pair == confidence_pair:
            raise ValueError("A calibration sample carries exactly one forecast pair")
        if duration_pair and (self.planned_minutes is None or self.actual_minutes is None):
            raise ValueError("A duration sample needs both planned and actual minutes")
        if confidence_pair and (self.confidence is None or self.kept is None):
            raise ValueError("A confidence sample needs both a confidence and an outcome")

    @property
    def actual_over_planned(self) -> float | None:
        """The measured/estimated ratio, or ``None`` for a confidence sample."""
        if self.actual_minutes is None or not self.planned_minutes:
            return None
        return self.actual_minutes / self.planned_minutes


@dataclass(frozen=True, slots=True)
class CalibrationReadout:
    """One forecast's error, stated with its sample size and definition.

    ``median_actual_over_planned`` is the median of measured/estimated minutes
    and is ``None`` when the forecast has no ratio (confidence) or no samples.
    ``wrong_count`` counts the samples the rule marks wrong. There is
    deliberately no score, no target and no kept-rate.
    """

    forecast: str
    sample_size: int
    median_actual_over_planned: float | None
    wrong_count: int
    definition: str
    samples: tuple[CalibrationSample, ...] = ()


def duration_is_wrong(planned_minutes: int, actual_minutes: int) -> bool:
    """The >50% rule, compared as an exact fraction so the boundary is exact.

    ``ratio > 1 + tolerance`` fails at exactly 1.5 and ``ratio < 1 - tolerance``
    fails at exactly 0.5, so an estimate that is missed by precisely half is
    *not* wrong on either side.
    """
    ratio = Fraction(actual_minutes, planned_minutes)
    return ratio < 1 - DURATION_TOLERANCE or ratio > 1 + DURATION_TOLERANCE


def confidence_is_wrong(confidence: int, *, kept: bool) -> bool:
    """A stated confidence contradicted by the outcome (3 is never wrong)."""
    if confidence >= CONFIDENCE_PREDICTS_KEPT_AT:
        return not kept
    if confidence <= CONFIDENCE_PREDICTS_MISS_AT:
        return kept
    return False


async def _duration_samples(
    db: AsyncSession, user_id: str, *, since: date | None
) -> list[CalibrationSample]:
    """One sample per completed task with an estimate and one measured block."""
    tasks = select(
        Task.id,
        Task.estimated_minutes,
        TimeBlock.id,
        TimeBlock.starts_at,
        TimeBlock.ends_at,
    ).where(
        Task.user_id == user_id,
        Task.status == "done",
        Task.deleted_at.is_(None),
        Task.estimated_minutes.is_not(None),
        Task.estimated_minutes > 0,
    )
    if since is not None:
        start_utc, _ = await day_bounds(db, user_id, since)
        tasks = tasks.where(Task.completed_at.is_not(None), Task.completed_at >= start_utc)

    rows = await db.execute(
        tasks.join(time_block_tasks, time_block_tasks.c.task_id == Task.id)
        .join(TimeBlock, TimeBlock.id == time_block_tasks.c.time_block_id)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "done",
            TimeBlock.ends_at.is_not(None),
        )
        .order_by(Task.id, TimeBlock.starts_at)
    )
    estimates: dict[str, int] = {}
    measured: dict[str, int] = {}
    block_ids: set[str] = set()
    for task_id, estimated_minutes, block_id, starts_at, ends_at in rows.all():
        estimates[task_id] = estimated_minutes
        block_ids.add(block_id)
        measured[task_id] = measured.get(task_id, 0) + int(
            (ends_at - starts_at).total_seconds() // 60
        )

    # A block shared by several tasks measures the block, not any one task, so
    # find those blocks and refuse to attribute their minutes to a single task.
    shared_blocks: set[str] = set()
    if block_ids:
        shared = await db.execute(
            select(time_block_tasks.c.time_block_id)
            .where(time_block_tasks.c.time_block_id.in_(block_ids))
            .group_by(time_block_tasks.c.time_block_id)
            .having(func.count(time_block_tasks.c.task_id) > 1)
        )
        shared_blocks = {row[0] for row in shared.all()}

    task_blocks = await db.execute(
        select(Task.id, time_block_tasks.c.time_block_id)
        .where(Task.id.in_(list(estimates)), Task.user_id == user_id)
        .join(time_block_tasks, time_block_tasks.c.task_id == Task.id)
    )
    tasks_with_shared_block = {
        task_id for task_id, block_id in task_blocks.all() if block_id in shared_blocks
    }

    samples: list[CalibrationSample] = []
    for task_id, planned_minutes in estimates.items():
        if task_id in tasks_with_shared_block:
            continue
        actual_minutes = measured.get(task_id, 0)
        if actual_minutes <= 0:
            continue
        samples.append(
            CalibrationSample(
                ref_type="task",
                ref_id=task_id,
                planned_minutes=planned_minutes,
                actual_minutes=actual_minutes,
                wrong=duration_is_wrong(planned_minutes, actual_minutes),
            )
        )
    return samples


def _readout(
    forecast: str, definition: str, samples: list[CalibrationSample]
) -> CalibrationReadout:
    ratios = [ratio for sample in samples if (ratio := sample.actual_over_planned) is not None]
    return CalibrationReadout(
        forecast=forecast,
        sample_size=len(samples),
        median_actual_over_planned=median(ratios) if ratios else None,
        wrong_count=sum(1 for sample in samples if sample.wrong),
        definition=definition,
        samples=tuple(samples),
    )


async def task_duration_forecast(
    db: AsyncSession, user_id: str, *, since: date | None = None
) -> CalibrationReadout:
    """Planned versus measured task duration for the user's completed tasks.

    ``since`` is an inclusive user-local completion date, resolved through the
    clock seam. Owner scoping is explicit: only this user's tasks and blocks are
    read, so another user's durations can never enter the median.
    """
    samples = await _duration_samples(db, user_id, since=since)
    return _readout(TASK_DURATION_FORECAST, TASK_DURATION_DEFINITION, samples)


async def confidence_calibration(db: AsyncSession, user_id: str) -> CalibrationReadout:
    """Stated confidence versus the terminal outcome, for one user's promises.

    Open promises are not samples: the outcome is unknown until the promise is
    kept, moved or dropped, and the rule is about a contradiction, not a guess.
    """
    rows = await db.execute(
        select(Commitment.id, Commitment.confidence, Commitment.status).where(
            Commitment.user_id == user_id,
            Commitment.status.in_(TERMINAL_STATUSES),
            Commitment.confidence.is_not(None),
        )
    )
    samples: list[CalibrationSample] = []
    for commitment_id, confidence, status in rows.all():
        if confidence < CONFIDENCE_MIN or confidence > CONFIDENCE_MAX:
            continue
        kept = status == KEPT_STATUS
        samples.append(
            CalibrationSample(
                ref_type="commitment",
                ref_id=commitment_id,
                confidence=confidence,
                kept=kept,
                wrong=confidence_is_wrong(confidence, kept=kept),
            )
        )
    return _readout(COMMITMENT_CONFIDENCE_FORECAST, CONFIDENCE_DEFINITION, samples)


__all__ = [
    "COMMITMENT_CONFIDENCE_FORECAST",
    "CONFIDENCE_DEFINITION",
    "CONFIDENCE_PREDICTS_KEPT_AT",
    "CONFIDENCE_PREDICTS_MISS_AT",
    "DURATION_TOLERANCE",
    "TASK_DURATION_DEFINITION",
    "TASK_DURATION_FORECAST",
    "TERMINAL_STATUSES",
    "CalibrationReadout",
    "CalibrationSample",
    "confidence_calibration",
    "confidence_is_wrong",
    "duration_is_wrong",
    "task_duration_forecast",
]
