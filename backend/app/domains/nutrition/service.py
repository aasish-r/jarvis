import logging
from datetime import date as date_type
from datetime import time as time_type

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.foods.models import MealIngredient
from app.domains.nutrition.models import NutritionLog

logger = logging.getLogger(__name__)

MAIN_MEAL_TYPES = frozenset({"breakfast", "lunch", "dinner"})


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


def _parse_time_str(val: str | None) -> time_type | None:
    if not val:
        return None
    try:
        h, m = val.split(":")
        return time_type(int(h), int(m))
    except (ValueError, IndexError):
        return None


def _ingredient_kwargs(ing: dict) -> dict:
    # Coerce defaults for fields the schema/DB declare as non-null. LLM
    # extraction sometimes omits raw_text/kcal/confidence/source; we fall back
    # rather than 500-ing on a NOT NULL constraint.
    return dict(
        raw_text=ing.get("raw_text") or "",
        name=ing["name"],
        qty=ing["qty"],
        unit=ing["unit"],
        grams_equivalent=ing.get("grams_equivalent") or 0,
        kcal=ing.get("kcal") or 0,
        protein_g=ing.get("protein_g") or 0,
        carbs_g=ing.get("carbs_g") or 0,
        fat_g=ing.get("fat_g") or 0,
        fiber_g=ing.get("fiber_g"),
        confidence=ing.get("confidence") or "medium",
        source=ing.get("source") or "unresolved",
        food_item_id=ing.get("food_item_id"),
        user_edited=ing.get("user_edited", False),
    )


def _recompute_totals(log: NutritionLog, ingredients: list[MealIngredient]) -> None:
    # Exclude 0-kcal unresolved rows (per spec 6.2)
    countable = [i for i in ingredients if not (i.source == "unresolved" and i.kcal == 0)]
    log.total_kcal = sum(i.kcal for i in countable) or None
    log.total_protein_g = sum(i.protein_g for i in countable) or None
    log.total_carbs_g = sum(i.carbs_g for i in countable) or None
    log.total_fat_g = sum(i.fat_g for i in countable) or None
    fibers = [i.fiber_g for i in countable if i.fiber_g is not None]
    log.total_fiber_g = sum(fibers) if fibers else None


async def confirm_meal_with_ingredients(
    db: AsyncSession,
    user_id: str,
    parsed: dict,
    source_id: str | None,
    log_date: date_type,
) -> NutritionLog:
    # Belt-and-braces: nutrition_logs.meal_type is NOT NULL. `dict.get(k, default)`
    # returns the explicit None when the key exists with value None — so we use
    # `or "meal"` instead of the default arg.
    log = NutritionLog(
        user_id=user_id,
        source_id=source_id,
        date=log_date,
        meal_type=(parsed.get("meal_type") or "meal"),
        meal_name=parsed.get("meal_name"),
        description=parsed.get("description") or parsed.get("meal_name") or "meal",
        consumed_at_time=_parse_time_str(parsed.get("consumed_at_time")),
        is_cheat_meal=parsed.get("is_cheat_meal", False),
        notes=parsed.get("notes"),
        water_ml=parsed.get("water_ml"),
        # Phase 4 portion math: persist prepared_total_g + consumed_g verbatim
        # from parsed_data. Plan 04-02 already scaled the ingredient kcal/macros
        # against this ratio, so the rows are written verbatim and the totals
        # land scaled. Legacy meals (no portion fields in parsed) persist NULL.
        prepared_total_g=parsed.get("prepared_total_g"),
        consumed_g=parsed.get("consumed_g"),
        status="confirmed",
    )
    db.add(log)
    await db.flush()

    ingredients: list[MealIngredient] = []
    for ing in parsed.get("ingredients", []):
        row = MealIngredient(nutrition_log_id=log.id, **_ingredient_kwargs(ing))
        db.add(row)
        ingredients.append(row)
    await db.flush()
    _recompute_totals(log, ingredients)

    # Fail-loud: when consumed_g is set but prepared_total_g resolved to None or 0,
    # parsed_data already nulled its totals (Plan 04-02). Mirror that on the
    # persisted columns — _recompute_totals would otherwise sum any
    # user_declared-kcal-but-zero-grams ingredients into a non-None total and
    # silently mask the bad portion math. See `04-CONTEXT.md` fail-loud rule.
    if parsed.get("consumed_g") is not None and (
        parsed.get("prepared_total_g") is None or parsed.get("prepared_total_g") <= 0
    ):
        log.total_kcal = None
        log.total_protein_g = None
        log.total_carbs_g = None
        log.total_fat_g = None
        log.total_fiber_g = None

    await db.flush()
    await db.refresh(log)
    return log


async def create_skip(
    db: AsyncSession,
    user_id: str,
    log_date: date_type,
    meal_type: str,
    source_id: str | None = None,
) -> NutritionLog:
    """Record that the user explicitly skipped one of the three main meals.

    A skip is a confirmed NutritionLog row with is_skipped=True and total_kcal=0.
    Idempotent: returns the existing skip if one already exists for
    (user_id, date, meal_type). Raises ValueError if meal_type is not one of
    breakfast/lunch/dinner, or if a non-skipped meal of that type already
    exists for that day.
    """
    if meal_type not in MAIN_MEAL_TYPES:
        raise ValueError(
            f"meal_type must be one of {tuple(sorted(MAIN_MEAL_TYPES))}, got {meal_type!r}"
        )
    existing = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user_id,
                    NutritionLog.date == log_date,
                    NutritionLog.meal_type == meal_type,
                )
            )
        )
        .scalars()
        .all()
    )
    for row in existing:
        if row.is_skipped:
            return row
    if existing:
        raise ValueError(
            f"{meal_type} already logged for {log_date.isoformat()}; "
            "delete the meal before recording a skip"
        )
    log = NutritionLog(
        user_id=user_id,
        source_id=source_id,
        date=log_date,
        meal_type=meal_type,
        description="Skipped",
        total_kcal=0,
        is_skipped=True,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    await db.refresh(log)
    logger.info(
        "Nutrition skip created id=%s user=%s meal=%s date=%s",
        log.id,
        user_id,
        meal_type,
        log_date,
    )
    return log


async def update_meal_ingredients(
    db: AsyncSession,
    log: NutritionLog,
    new_ingredients: list[dict],
) -> NutritionLog:
    existing = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    for row in existing:
        await db.delete(row)
    await db.flush()

    rebuilt: list[MealIngredient] = []
    for ing in new_ingredients:
        row = MealIngredient(nutrition_log_id=log.id, **_ingredient_kwargs(ing))
        db.add(row)
        rebuilt.append(row)
    await db.flush()
    _recompute_totals(log, rebuilt)
    await db.flush()
    await db.refresh(log)
    return log
