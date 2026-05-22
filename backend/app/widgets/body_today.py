import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "body_today", user_id)
    today_d = await today(db, user_id)

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id,
            PhysicalFitnessLog.date == today_d,
            PhysicalFitnessLog.status == "confirmed",
        )
    )
    nutrition = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id,
            NutritionLog.date == today_d,
            NutritionLog.status == "confirmed",
        )
    )
    sleep = await db.execute(
        select(SleepLog).where(
            SleepLog.user_id == user_id, SleepLog.date == today_d, SleepLog.status == "confirmed"
        )
    )

    fitness_logs = fitness.scalars().all()
    nutrition_logs = nutrition.scalars().all()
    sleep_logs = sleep.scalars().all()

    entries: list[dict[str, str]] = []

    total_minutes = sum(f.duration_minutes or 0 for f in fitness_logs)
    if fitness_logs:
        names = [f.exercise_name for f in fitness_logs if f.exercise_name]
        label = ", ".join(names) if names else "Movement"
        entries.append(
            {"label": label, "value": f"{total_minutes} min" if total_minutes else "logged"}
        )

    total_kcal = sum((n.total_kcal or 0) for n in nutrition_logs)
    if nutrition_logs:
        entries.append(
            {
                "label": f"Meals ({len(nutrition_logs)})",
                "value": f"{int(total_kcal)} kcal" if total_kcal else "logged",
            }
        )

    for s in sleep_logs:
        if s.bed_time and s.wake_time:
            entries.append({"label": "Sleep", "value": f"{s.bed_time}–{s.wake_time}"})
        elif s.quality_score is not None:
            entries.append({"label": "Sleep", "value": f"quality {s.quality_score}/10"})

    return {"entries": entries}
