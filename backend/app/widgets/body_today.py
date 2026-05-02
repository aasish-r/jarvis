import logging

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "body_today", user_id)
    today = date.today()

    fitness = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.user_id == user_id,
            PhysicalFitnessLog.date == today,
            PhysicalFitnessLog.status == "confirmed",
        )
    )
    nutrition = await db.execute(
        select(NutritionLog).where(
            NutritionLog.user_id == user_id,
            NutritionLog.date == today,
            NutritionLog.status == "confirmed",
        )
    )
    sleep = await db.execute(
        select(SleepLog).where(
            SleepLog.user_id == user_id, SleepLog.date == today, SleepLog.status == "confirmed"
        )
    )

    return {
        "fitness": [
            {"type": f.log_type, "exercise": f.exercise_name, "duration": f.duration_minutes}
            for f in fitness.scalars().all()
        ],
        "nutrition": [
            {"meal_type": n.meal_type, "description": n.description}
            for n in nutrition.scalars().all()
        ],
        "sleep": [
            {"bed_time": str(s.bed_time), "wake_time": str(s.wake_time), "quality": s.quality_score}
            for s in sleep.scalars().all()
        ],
    }
