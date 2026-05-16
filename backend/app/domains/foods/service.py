import logging
import re
import uuid

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.foods.models import FoodItem

logger = logging.getLogger(__name__)


def normalize(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[^a-z0-9 ]+", "", n)
    return re.sub(r"\s+", " ", n)


async def search_foods(db: AsyncSession, user_id: str, q: str, limit: int = 10) -> list[FoodItem]:
    norm = normalize(q)
    pattern = f"%{norm}%"
    stmt = (
        select(FoodItem)
        .where(or_(FoodItem.name_normalized.like(pattern), FoodItem.name.like(pattern)))
        .order_by(desc(FoodItem.created_by == user_id), FoodItem.confidence.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


async def upsert_user_correction(
    db: AsyncSession,
    user_id: str,
    name: str,
    kcal_per_100g: float,
    protein_g_per_100g: float | None,
    carbs_g_per_100g: float | None,
    fat_g_per_100g: float | None,
    fiber_g_per_100g: float | None,
) -> FoodItem:
    norm = normalize(name)
    stmt = select(FoodItem).where(FoodItem.created_by == user_id, FoodItem.name_normalized == norm)
    food = (await db.execute(stmt)).scalar_one_or_none()
    if food is None:
        food = FoodItem(
            id=str(uuid.uuid4()),
            name=name.lower(),
            name_normalized=norm,
            aliases=[],
            kcal_per_100g=kcal_per_100g,
            protein_g_per_100g=protein_g_per_100g,
            carbs_g_per_100g=carbs_g_per_100g,
            fat_g_per_100g=fat_g_per_100g,
            fiber_g_per_100g=fiber_g_per_100g,
            source="user",
            confidence="high",
            created_by=user_id,
        )
        db.add(food)
    else:
        food.kcal_per_100g = kcal_per_100g
        food.protein_g_per_100g = protein_g_per_100g
        food.carbs_g_per_100g = carbs_g_per_100g
        food.fat_g_per_100g = fat_g_per_100g
        food.fiber_g_per_100g = fiber_g_per_100g
    await db.flush()
    await db.refresh(food)
    return food
