from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.nutrition.models import NutritionLog


async def list_nutrition_logs(db: AsyncSession, user_id: str) -> list[NutritionLog]:
    result = await db.execute(select(NutritionLog).where(NutritionLog.user_id == user_id))
    return list(result.scalars().all())


async def get_nutrition_log(db: AsyncSession, user_id: str, log_id: str) -> Optional[NutritionLog]:
    result = await db.execute(
        select(NutritionLog).where(NutritionLog.id == log_id, NutritionLog.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_nutrition_log(db: AsyncSession, user_id: str, data: dict) -> NutritionLog:
    nutrition_log = NutritionLog(user_id=user_id, **data)
    db.add(nutrition_log)
    await db.flush()
    await db.refresh(nutrition_log)
    return nutrition_log


async def update_nutrition_log(db: AsyncSession, nutrition_log: NutritionLog, data: dict) -> NutritionLog:
    for key, value in data.items():
        setattr(nutrition_log, key, value)
    await db.flush()
    await db.refresh(nutrition_log)
    return nutrition_log


async def delete_nutrition_log(db: AsyncSession, nutrition_log: NutritionLog) -> None:
    await db.delete(nutrition_log)
    await db.flush()