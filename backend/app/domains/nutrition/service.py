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


def _unscale_existing_to_recipe(rows: list[MealIngredient], old_ratio: float) -> list[dict]:
    """Recover recipe-view ingredient dicts from persisted (scaled) rows.

    Persisted MealIngredient.kcal/macros are SCALED (consumed-view) per the wire
    contract. To rescale by a NEW portion ratio without losing precision we first
    "un-scale" by the OLD ratio (= consumed_g / prepared_total_g at write time)
    to recover the recipe-view kcal/macros, then the caller re-scales them.
    grams_equivalent stays as the prepared-view grams (recipe view) per
    CONTEXT D-04 + SPEC §constraint.
    """
    if old_ratio <= 0:
        old_ratio = 1.0
    out: list[dict] = []
    for r in rows:
        recipe = {
            "raw_text": r.raw_text,
            "name": r.name,
            "qty": r.qty,
            "unit": r.unit,
            "grams_equivalent": r.grams_equivalent,
            "kcal": (r.kcal or 0) / old_ratio,
            "protein_g": (r.protein_g or 0) / old_ratio,
            "carbs_g": (r.carbs_g or 0) / old_ratio,
            "fat_g": (r.fat_g or 0) / old_ratio,
            "fiber_g": (r.fiber_g / old_ratio) if r.fiber_g is not None else None,
            "confidence": r.confidence,
            "source": r.source,
            "food_item_id": r.food_item_id,
            "user_edited": r.user_edited,
        }
        out.append(recipe)
    return out


async def update_meal_ingredients(
    db: AsyncSession,
    log: NutritionLog,
    new_ingredients: list[dict] | None = None,
    *,
    prepared_total_g: float | None = None,
    consumed_g: float | None = None,
) -> NutritionLog:
    """Replace meal ingredients and/or rescale by portion ratio.

    Behavior matrix (SPEC-5 + SPEC-7, see CONTEXT D-04 for the wire contract Plan 04-04 follows):

    - Case A — `new_ingredients` is a list AND portion fields are absent (both None):
      Legacy path. Delete + rebuild rows verbatim from `new_ingredients`. Do NOT
      touch log.prepared_total_g / log.consumed_g. Behavior identical to today.

    - Case B — `new_ingredients` is a list AND portion fields are provided:
      `new_ingredients` carries RECIPE-VIEW kcal/macros; the function multiplies
      each ingredient's kcal/macros by `consumed_g / prepared_total_g` before
      persisting. `grams_equivalent` is NEVER touched (recipe view per
      CONTEXT D-04 + SPEC §constraint). Fail-loud: when prepared_total_g <= 0
      with consumed_g set, totals are nulled and ingredient kcal/macros stay at
      their input recipe-view values.

    - Case C — `new_ingredients is None` AND portion fields are provided
      (rescale-only path, SPEC-7 portion-only PATCH):
      Un-scale existing rows by the OLD ratio (= log.consumed_g / log.prepared_total_g
      at function entry, defaulting to 1.0 when either is None) to recover the
      recipe view, then re-scale by the NEW ratio. Implemented by synthesizing
      new_ingredients from existing rows and falling through into Case B.

    - Case D — both None: no-op. Returns log immediately.
    """
    has_new_ingredients = new_ingredients is not None
    has_portion = prepared_total_g is not None or consumed_g is not None

    # Case D: nothing to do — defensive guard so a route bug can't blow away rows.
    if not has_new_ingredients and not has_portion:
        return log

    # Case C: synthesize recipe-view ingredients by un-scaling existing rows by
    # the OLD ratio, then fall through to Case B logic with the synthesized list.
    if not has_new_ingredients:
        existing_rows = (
            (
                await db.execute(
                    select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)
                )
            )
            .scalars()
            .all()
        )
        old_consumed = log.consumed_g
        old_prepared = log.prepared_total_g
        if old_consumed is not None and old_prepared is not None and old_prepared > 0:
            old_ratio = old_consumed / old_prepared
        else:
            # Legacy meal (both portion fields None) — stored values ARE recipe-view
            # because no scaling has happened yet. ratio=1.0 is a passthrough.
            old_ratio = 1.0
        new_ingredients = _unscale_existing_to_recipe(list(existing_rows), old_ratio)

    # Now we always have a list of recipe-view (or legacy verbatim) dicts.
    # Compute the scaling ratio for the NEW portion (Case B path).
    if has_portion:
        log.prepared_total_g = prepared_total_g
        log.consumed_g = consumed_g

    if consumed_g is not None and prepared_total_g is not None and prepared_total_g > 0:
        ratio: float | None = consumed_g / prepared_total_g
    else:
        ratio = None

    # Delete then rebuild — same shape as the legacy delete-rebuild path.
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
        # Don't mutate caller's dicts. Apply scaling when ratio is available;
        # otherwise pass values through unchanged (Case A legacy or fail-loud).
        if ratio is not None:
            scaled = dict(ing)
            scaled["kcal"] = round((ing.get("kcal") or 0) * ratio, 1)
            scaled["protein_g"] = round((ing.get("protein_g") or 0) * ratio, 1)
            scaled["carbs_g"] = round((ing.get("carbs_g") or 0) * ratio, 1)
            scaled["fat_g"] = round((ing.get("fat_g") or 0) * ratio, 1)
            fiber_in = ing.get("fiber_g")
            scaled["fiber_g"] = round(fiber_in * ratio, 1) if fiber_in is not None else None
            payload = scaled
        else:
            payload = ing
        row = MealIngredient(nutrition_log_id=log.id, **_ingredient_kwargs(payload))
        db.add(row)
        rebuilt.append(row)
    await db.flush()
    _recompute_totals(log, rebuilt)

    # Fail-loud override: when consumed_g is set but prepared_total_g is None or
    # <= 0, null all totals (mirrors confirm_meal_with_ingredients + Plan 04-02
    # parsed_data behavior). Per-ingredient rows keep their input kcal/macros so
    # the user sees the recipe-view numbers when re-opening the editor.
    if consumed_g is not None and (prepared_total_g is None or prepared_total_g <= 0):
        log.total_kcal = None
        log.total_protein_g = None
        log.total_carbs_g = None
        log.total_fat_g = None
        log.total_fiber_g = None

    await db.flush()
    await db.refresh(log)
    return log
