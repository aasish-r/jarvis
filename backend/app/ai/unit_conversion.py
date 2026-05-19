"""Unit -> grams conversion table (qty, unit, food_hint) -> grams."""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.foods.models import UnitConversion
from app.domains.foods.service import normalize

UNIT_TO_GRAMS: dict[tuple[str, str | None], Callable[[float], float]] = {
    ("g", None): lambda qty: qty,
    ("ml", None): lambda qty: qty,  # 1g/ml assumption
    ("tbsp", "oil"): lambda qty: qty * 14,
    ("tbsp", None): lambda qty: qty * 15,
    ("tsp", None): lambda qty: qty * 5,
    ("cup", "rice_cooked"): lambda qty: qty * 195,
    ("cup", "dal_cooked"): lambda qty: qty * 200,
    ("cup", None): lambda qty: qty * 240,
    ("bowl", None): lambda qty: qty * 250,
    ("piece", "onion"): lambda qty: qty * 110,
    ("piece", "tomato"): lambda qty: qty * 90,
    ("piece", "egg"): lambda qty: qty * 50,
    ("piece", "roti"): lambda qty: qty * 40,
    ("slice", "bread"): lambda qty: qty * 28,
}


def to_grams(
    qty: float,
    unit: str,
    food_hint: str | None,
    fallback_serving_g: float | None,
) -> float | None:
    """Convert (qty, unit, food_hint) to grams. Returns None if unresolvable."""
    fn = UNIT_TO_GRAMS.get((unit, food_hint)) or UNIT_TO_GRAMS.get((unit, None))
    if fn is not None:
        return fn(qty)
    if fallback_serving_g is not None:
        return qty * fallback_serving_g
    return None


async def to_grams_async(
    qty: float,
    unit: str,
    food_name: str,
    db: AsyncSession,
    user_id: str,
    food_hint: str | None = None,
    fallback_serving_g: float | None = None,
) -> tuple[float | None, bool]:
    """Async unit conversion with user DB lookup priority.

    Returns (grams, from_user_conversion) tuple.
    Priority chain:
      1. User's saved UnitConversion row (food_name_normalized + unit match)
      2. Hardcoded UNIT_TO_GRAMS dict
      3. fallback_serving_g * qty
      4. (None, False) if all fail
    """
    # 1. Query user's saved unit conversions
    norm = normalize(food_name)
    stmt = (
        select(UnitConversion)
        .where(
            UnitConversion.user_id == user_id,
            UnitConversion.food_name_normalized == norm,
            UnitConversion.unit == unit,
        )
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is not None:
        return (qty * row.grams_per_unit, True)

    # 2. Hardcoded dict fallback
    fn = UNIT_TO_GRAMS.get((unit, food_hint)) or UNIT_TO_GRAMS.get((unit, None))
    if fn is not None:
        return (fn(qty), False)

    # 3. fallback_serving_g
    if fallback_serving_g is not None:
        return (qty * fallback_serving_g, False)

    # 4. Unresolvable
    return (None, False)
