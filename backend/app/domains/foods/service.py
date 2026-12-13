import logging
import re
import uuid

from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.foods.models import FoodItem, UnitConversion

logger = logging.getLogger(__name__)


def normalize(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[^a-z0-9 ]+", "", n)
    return re.sub(r"\s+", " ", n)


async def search_foods(db: AsyncSession, user_id: str, q: str, limit: int = 10) -> list[FoodItem]:
    norm = normalize(q)
    stmt = (
        select(FoodItem)
        .where(
            or_(
                FoodItem.name_normalized.icontains(norm, autoescape=True),
                FoodItem.name.icontains(norm, autoescape=True),
            )
        )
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
    write_effect(EffectResource.fitness)
    return food


async def upsert_unit_conversion(
    db: AsyncSession,
    user_id: str,
    food_name: str,
    unit: str,
    qty: float,
    grams_total: float,
) -> UnitConversion:
    norm = normalize(food_name)
    grams_per_unit = grams_total / qty
    stmt = select(UnitConversion).where(
        UnitConversion.user_id == user_id,
        UnitConversion.food_name_normalized == norm,
        UnitConversion.unit == unit,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        existing.grams_per_unit = grams_per_unit
        await db.flush()
        await db.refresh(existing)
        write_effect(EffectResource.fitness)
        return existing
    conv = UnitConversion(
        id=str(uuid.uuid4()),
        user_id=user_id,
        food_name=food_name,
        food_name_normalized=norm,
        unit=unit,
        grams_per_unit=grams_per_unit,
    )
    db.add(conv)
    await db.flush()
    await db.refresh(conv)
    write_effect(EffectResource.fitness)
    return conv


async def list_unit_conversions(
    db: AsyncSession, user_id: str, food_name: str
) -> list[UnitConversion]:
    norm = normalize(food_name)
    stmt = select(UnitConversion).where(
        UnitConversion.user_id == user_id,
        UnitConversion.food_name_normalized == norm,
    )
    return list((await db.execute(stmt)).scalars().all())
