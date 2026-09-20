"""Which days have any logged physical-health data — powers the day nav's dots."""

from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.nutrition.models import NutritionLog


async def list_days_with_data(
    db: AsyncSession, user_id: str, start: date_type, end: date_type
) -> list[str]:
    """ISO dates in [start, end] with at least one confirmed meal, workout, or weigh-in.

    A skipped meal counts as data: it is a tracked decision, matching the "tracked day"
    notion the deficit math uses for main meals.
    """
    days: set[date_type] = set()

    meal_dates = await db.execute(
        select(NutritionLog.date).where(
            NutritionLog.user_id == user_id,
            NutritionLog.status == "confirmed",
            NutritionLog.date >= start,
            NutritionLog.date <= end,
        )
    )
    days.update(meal_dates.scalars().all())

    workout_dates = await db.execute(
        select(PhysicalFitnessLog.date).where(
            PhysicalFitnessLog.user_id == user_id,
            PhysicalFitnessLog.status == "confirmed",
            PhysicalFitnessLog.date >= start,
            PhysicalFitnessLog.date <= end,
        )
    )
    days.update(workout_dates.scalars().all())

    weight_dates = await db.execute(
        select(WeightLog.date).where(
            WeightLog.user_id == user_id,
            WeightLog.status == "confirmed",
            WeightLog.date >= start,
            WeightLog.date <= end,
        )
    )
    days.update(weight_dates.scalars().all())

    return [d.isoformat() for d in sorted(days)]
