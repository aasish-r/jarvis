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

# Units where fallback_serving_g (a food's default serving size) is a meaningful
# multiplier — i.e. the unit semantically means "one serving". For shape-agnostic
# units like "spray", "shot", "splash", "drop", multiplying by serving_weight_g
# is nonsense (10 sprays of oil × 14g/serving = 140g → 1237 kcal). Those must
# fail loudly to None; the LLM is expected to provide grams_per_unit alongside
# the ingredient when it uses an unusual unit.
_SERVING_SHAPED_UNITS = frozenset(
    {
        "serving",
        "servings",
        "portion",
        "portions",
        "scoop",
        "scoops",
        "piece",
        "pieces",
        "slice",
        "slices",
        "bar",
        "bars",
        "unit",
        "units",
        "item",
        "items",
    }
)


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
    if fallback_serving_g is not None and unit.lower() in _SERVING_SHAPED_UNITS:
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
    llm_grams_per_unit: float | None = None,
) -> tuple[float | None, bool]:
    """Async unit conversion with user DB lookup priority.

    Returns (grams, from_user_conversion) tuple.
    Priority chain:
      1. User's saved UnitConversion row (food_name_normalized + unit match)
      2. Hardcoded UNIT_TO_GRAMS dict
      3. LLM-supplied grams_per_unit (for novel units like "spray", "shot")
      4. fallback_serving_g * qty — only for serving-shaped units
      5. (None, False) if all fail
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

    # 2. Hardcoded dict
    fn = UNIT_TO_GRAMS.get((unit, food_hint)) or UNIT_TO_GRAMS.get((unit, None))
    if fn is not None:
        return (fn(qty), False)

    # 3. LLM-supplied grams_per_unit for novel units. The LLM is prompted to
    #    fill this in whenever it uses an unusual unit (spray, shot, splash...).
    if llm_grams_per_unit is not None and llm_grams_per_unit > 0:
        return (qty * llm_grams_per_unit, False)

    # 4. fallback_serving_g — only when unit is "serving-shaped" (one of these
    #    units semantically means "one serving"). For shape-agnostic units like
    #    "spray" or "shot", multiplying by a food's tbsp-sized serving_weight_g
    #    produces absurd grams (10 sprays * 14g = 140g of oil → 1237 kcal).
    if fallback_serving_g is not None and unit.lower() in _SERVING_SHAPED_UNITS:
        return (qty * fallback_serving_g, False)

    # 5. Unresolvable
    return (None, False)
