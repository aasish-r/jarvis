"""A goal's current value, read from the data its ``measure`` names (#555, ADR-0061).

A goal with a ``measure`` never has its progress typed in: on every read the
goals service replaces ``current_value`` with the number this module derives,
so ``GET /api/goals``, ``goals.list`` and the Health page agree.

- ``weight``: the latest confirmed weigh-in (kg).
- ``sleep``: average hours a night over the last 7 completed nights (sleep logs
  and Health Connect, through the sleep domain's inference read).
- ``steps``: this week's steps (Health Connect days, plus logged step walks on
  days Health Connect has none).
- ``workouts``: this week's confirmed workouts.
- ``kcal``: average kcal a day over the last 7 days that have meals.

"This week" is the owner's local Monday-anchored week. The fitness and Health
Connect tables are named rather than imported: the fitness domain imports the
goals service, so importing either domain here would close a domain cycle
(``tests/test_domain_import_graph.py``). Nutrition and sleep don't import goals.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import Date, Float, Integer, String, column, func, select, table
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.time import today as user_today
from app.core.time import week_span
from app.domains.goals.models import Goal
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.service import read_sleep_inference

#: ``fitness.weight_models.WeightLog``, named rather than imported (see above).
WEIGHT_LOGS = table(
    "weight_logs",
    column("id", String),
    column("user_id", String),
    column("date", Date),
    column("weight_kg", Float),
    column("status", String),
    column("created_at"),
)
#: ``fitness.models.PhysicalFitnessLog``.
FITNESS_LOGS = table(
    "physical_fitness_logs",
    column("id", String),
    column("user_id", String),
    column("date", Date),
    column("value", Float),
    column("unit", String),
    column("status", String),
)
#: A workout is a confirmed fitness log that isn't a steps-only walk (#555). The
#: Steps & workouts card counts with ``count_workouts`` too, so the goal and the
#: card always agree.
_IS_WORKOUT = (FITNESS_LOGS.c.status == "confirmed") & (
    func.lower(func.coalesce(FITNESS_LOGS.c.unit, "")) != "steps"
)


async def count_workouts(db: AsyncSession, user_id: str, start: date, end: date) -> int:
    """Workouts logged from ``start`` to ``end`` inclusive, by the one definition."""
    return int(
        await db.scalar(
            select(func.count(FITNESS_LOGS.c.id)).where(
                FITNESS_LOGS.c.user_id == user_id,
                _IS_WORKOUT,
                FITNESS_LOGS.c.date >= start,
                FITNESS_LOGS.c.date <= end,
            )
        )
        or 0
    )


#: ``health_connect.models.HealthConnectDailyActivity``.
DAILY_ACTIVITY = table(
    "health_connect_daily_activity",
    column("user_id", String),
    column("date", Date),
    column("steps", Integer),
)

#: The unit each measure's value is read in.
MEASURE_UNITS: dict[str, str] = {
    "weight": "kg",
    "sleep": "h",
    "steps": "steps",
    "workouts": "workouts",
    "kcal": "kcal",
}

#: Measures whose value is a running total for the current week.
WEEKLY_MEASURES = frozenset({"steps", "workouts"})

SLEEP_NIGHTS = 7
KCAL_DAYS = 7


@dataclass(frozen=True)
class MeasureReading:
    """What the data says right now; ``value`` is ``None`` when there is no data."""

    measure: str
    value: float | None
    #: The day of the newest data the value came from.
    as_of: date | None


@dataclass(frozen=True)
class WeightBaseline:
    """Where a weight goal started: the weigh-in nearest its start date."""

    kg: float
    on: date


async def read_measure(db: AsyncSession, user_id: str, measure: str, today: date) -> MeasureReading:
    if measure == "weight":
        return await _weight(db, user_id)
    if measure == "sleep":
        return await _sleep(db, user_id)
    if measure == "steps":
        return await _steps(db, user_id, today)
    if measure == "workouts":
        return await _workouts(db, user_id, today)
    if measure == "kcal":
        return await _kcal(db, user_id, today)
    return MeasureReading(measure=measure, value=None, as_of=None)


async def read_measures(
    db: AsyncSession, user_id: str, measures: Sequence[str], today: date
) -> dict[str, MeasureReading]:
    """One reading per distinct measure (goals sharing a measure share a read)."""
    return {m: await read_measure(db, user_id, m, today) for m in dict.fromkeys(measures)}


async def apply_measured_values(db: AsyncSession, user_id: str, goals: Sequence[Goal]) -> None:
    """Replace ``current_value`` on each measured goal with the derived number.

    The value is set as the loaded (committed) state, so a read never writes the
    row; a goal whose measure has no data yet keeps its stored value.
    """
    measured = [goal for goal in goals if goal.measure]
    if not measured:
        return
    today = await user_today(db, user_id)
    readings = await read_measures(db, user_id, [goal.measure for goal in measured], today)
    for goal in measured:
        reading = readings[goal.measure]
        if reading.value is not None:
            set_committed_value(goal, "current_value", reading.value)


async def weight_baseline(db: AsyncSession, user_id: str, start: date) -> WeightBaseline | None:
    """The last weigh-in before the goal's start day, else its first one since.

    A weigh-in on the start day itself may already be progress, so a baseline
    from an earlier day wins over it.
    """
    w = WEIGHT_LOGS.c
    picked = select(w.weight_kg, w.date).where(w.user_id == user_id, w.status == "confirmed")
    row = (
        await db.execute(
            picked.where(w.date < start).order_by(w.date.desc(), w.created_at.desc()).limit(1)
        )
    ).first()
    if row is None:
        row = (
            await db.execute(
                picked.where(w.date >= start).order_by(w.date.asc(), w.created_at.asc()).limit(1)
            )
        ).first()
    return WeightBaseline(kg=row.weight_kg, on=row.date) if row else None


async def _weight(db: AsyncSession, user_id: str) -> MeasureReading:
    w = WEIGHT_LOGS.c
    row = (
        await db.execute(
            select(w.weight_kg, w.date)
            .where(w.user_id == user_id, w.status == "confirmed")
            .order_by(w.date.desc(), w.created_at.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return MeasureReading("weight", None, None)
    return MeasureReading("weight", round(row.weight_kg, 1), row.date)


async def _sleep(db: AsyncSession, user_id: str) -> MeasureReading:
    picture = await read_sleep_inference(db, user_id, days=SLEEP_NIGHTS)
    hours: list[float] = []
    latest: date | None = None
    for night in picture.nights:
        window = night.resolved
        if window is None:
            continue
        hours.append((window.ends_at - window.starts_at).total_seconds() / 3600)
        latest = max(latest, night.local_date) if latest else night.local_date
    if not hours:
        return MeasureReading("sleep", None, None)
    return MeasureReading("sleep", round(sum(hours) / len(hours), 1), latest)


async def _steps(db: AsyncSession, user_id: str, today: date) -> MeasureReading:
    monday, _ = week_span(today)
    imported = (
        await db.execute(
            select(DAILY_ACTIVITY.c.date, DAILY_ACTIVITY.c.steps).where(
                DAILY_ACTIVITY.c.user_id == user_id,
                DAILY_ACTIVITY.c.date >= monday,
                DAILY_ACTIVITY.c.date <= today,
            )
        )
    ).all()
    by_day: dict[date, float] = {}
    for day, steps in imported:
        by_day[day] = by_day.get(day, 0) + (steps or 0)
    walks = (
        await db.execute(
            select(FITNESS_LOGS.c.date, FITNESS_LOGS.c.value).where(
                FITNESS_LOGS.c.user_id == user_id,
                FITNESS_LOGS.c.status == "confirmed",
                FITNESS_LOGS.c.date >= monday,
                FITNESS_LOGS.c.date <= today,
                func.lower(FITNESS_LOGS.c.unit).in_(("steps", "step")),
            )
        )
    ).all()
    logged: dict[date, float] = {}
    for day, value in walks:
        logged[day] = logged.get(day, 0) + (value or 0)
    for day, value in logged.items():
        by_day.setdefault(day, value)  # Health Connect's count wins on a day it has
    if not by_day:
        return MeasureReading("steps", None, None)
    return MeasureReading("steps", float(round(sum(by_day.values()))), max(by_day))


async def _workouts(db: AsyncSession, user_id: str, today: date) -> MeasureReading:
    monday, _ = week_span(today)
    count, latest = (
        await db.execute(
            select(func.count(FITNESS_LOGS.c.id), func.max(FITNESS_LOGS.c.date)).where(
                FITNESS_LOGS.c.user_id == user_id,
                _IS_WORKOUT,
                FITNESS_LOGS.c.date >= monday,
                FITNESS_LOGS.c.date <= today,
            )
        )
    ).one()
    if not count:
        # No workout yet this week still reads as 0 once the owner has ever logged one.
        ever = (
            await db.execute(
                select(func.max(FITNESS_LOGS.c.date)).where(
                    FITNESS_LOGS.c.user_id == user_id, _IS_WORKOUT
                )
            )
        ).scalar_one_or_none()
        return MeasureReading("workouts", 0.0 if ever else None, ever)
    return MeasureReading("workouts", float(count), latest)


async def _kcal(db: AsyncSession, user_id: str, today: date) -> MeasureReading:
    start = today - timedelta(days=KCAL_DAYS - 1)
    rows = (
        await db.execute(
            select(NutritionLog.date, func.sum(NutritionLog.total_kcal))
            .where(
                NutritionLog.user_id == user_id,
                NutritionLog.status == "confirmed",
                NutritionLog.is_skipped.is_(False),
                NutritionLog.date >= start,
                NutritionLog.date <= today,
            )
            .group_by(NutritionLog.date)
        )
    ).all()
    days = [(day, kcal or 0) for day, kcal in rows]
    if not days:
        return MeasureReading("kcal", None, None)
    average = sum(kcal for _, kcal in days) / len(days)
    return MeasureReading("kcal", float(round(average)), max(day for day, _ in days))
