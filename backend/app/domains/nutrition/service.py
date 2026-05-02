import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.nutrition.models import NutritionLog

logger = logging.getLogger(__name__)


async def list_nutrition_logs(db: AsyncSession, user_id: str) -> list[NutritionLog]:
    result = await db.execute(select(NutritionLog).where(NutritionLog.user_id == user_id))
    logs = list(result.scalars().all())
    logger.debug("Listed nutrition logs user=%s count=%d", user_id, len(logs))
    return logs


async def get_nutrition_log(db: AsyncSession, user_id: str, log_id: str) -> NutritionLog | None:
    result = await db.execute(
        select(NutritionLog).where(NutritionLog.id == log_id, NutritionLog.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_nutrition_log(db: AsyncSession, user_id: str, data: dict) -> NutritionLog:
    nutrition_log = NutritionLog(user_id=user_id, **data)
    db.add(nutrition_log)
    await db.flush()
    logger.info("Nutrition log created id=%s user=%s", nutrition_log.id, user_id)
    await db.refresh(nutrition_log)
    return nutrition_log


async def update_nutrition_log(
    db: AsyncSession, nutrition_log: NutritionLog, data: dict
) -> NutritionLog:
    for key, value in data.items():
        setattr(nutrition_log, key, value)
    await db.flush()
    await db.refresh(nutrition_log)
    logger.info("Nutrition log updated id=%s user=%s", nutrition_log.id, nutrition_log.user_id)
    return nutrition_log


async def delete_nutrition_log(db: AsyncSession, nutrition_log: NutritionLog) -> None:
    logger.info("Nutrition log deleted id=%s user=%s", nutrition_log.id, nutrition_log.user_id)
    await db.delete(nutrition_log)
    await db.flush()
