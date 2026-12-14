"""HTTP surface for the nutrition domain.

The nutrition-log CRUD shape comes from
:func:`app.core.resource_router.owned_resource_router`; the nutrition service
owns the resource (and the `fitness` Effect nutrition writes declare). The skip
route and the legacy fitness-surface meal read/patch endpoints keep hand-written
handlers.

The log CRUD lives under /api/nutrition; the meal read/patch endpoints
historically lived on the fitness surface, so they keep that prefix (and its
tag) to stay wire-compatible with existing clients.
"""

from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.core.resource_router import owned_resource_router
from app.domains.foods.models import MealIngredient
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.schemas import (
    MealIngredientItem,
    MealPatchRequest,
    NutritionCreate,
    NutritionLogWithIngredients,
    NutritionResponse,
    NutritionSkipCreate,
    NutritionUpdate,
)
from app.domains.nutrition.service import (
    create_skip,
    get_nutrition_log,
    list_nutrition_logs_for_day,
    nutrition_logs,
    update_meal_ingredients,
)

router = APIRouter()
logs_router = owned_resource_router(
    nutrition_logs,
    prefix="/api/nutrition",
    tag="nutrition",
    entity="Nutrition log",
    response_model=NutritionResponse,
    collection_path="/logs",
    create_model=NutritionCreate,
    update_model=NutritionUpdate,
    include_list=False,
)
meals_router = APIRouter(prefix="/api/fitness", tags=["fitness"])


@logs_router.post("/skips", response_model=NutritionResponse, status_code=status.HTTP_201_CREATED)
async def create_skip_route(
    req: NutritionSkipCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        log = await create_skip(db, current_user.id, req.date, req.meal_type)
    except ValueError as e:
        msg = str(e)
        code = status.HTTP_409_CONFLICT if "already logged" in msg else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=msg) from e
    await db.commit()
    return NutritionResponse.model_validate(log)


async def _serialize_meal(db: AsyncSession, log: NutritionLog) -> NutritionLogWithIngredients:
    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    return NutritionLogWithIngredients(
        id=log.id,
        date=log.date,
        meal_type=log.meal_type,
        meal_name=log.meal_name,
        description=log.description,
        consumed_at_time=log.consumed_at_time,
        total_kcal=log.total_kcal,
        total_protein_g=log.total_protein_g,
        total_carbs_g=log.total_carbs_g,
        total_fat_g=log.total_fat_g,
        total_fiber_g=log.total_fiber_g,
        prepared_total_g=log.prepared_total_g,
        consumed_g=log.consumed_g,
        is_cheat_meal=log.is_cheat_meal,
        is_skipped=log.is_skipped,
        notes=log.notes,
        status=log.status,
        ingredients=[MealIngredientItem.model_validate(r, from_attributes=True) for r in rows],
    )


@meals_router.get("/meals")
async def meals_route(
    date: date_type = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await list_nutrition_logs_for_day(db, current_user.id, date)
    meals = [await _serialize_meal(db, log) for log in rows]
    return {"meals": meals}


@meals_router.patch("/meals/{meal_id}", response_model=NutritionLogWithIngredients)
async def patch_meal_route(
    meal_id: str,
    req: MealPatchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_nutrition_log(db, current_user.id, meal_id)
    if log is None:
        raise HTTPException(status_code=404, detail="Meal not found")

    data = req.model_dump(exclude_unset=True)
    if "meal_name" in data:
        log.meal_name = data["meal_name"]
    if "is_cheat_meal" in data:
        log.is_cheat_meal = data["is_cheat_meal"]
    if "consumed_at_time" in data:
        log.consumed_at_time = data["consumed_at_time"]

    # Phase 4 portion math: route through update_meal_ingredients for both the
    # new-ingredients path (Case B) and the rescale-only path (Case C). When
    # only one of {prepared_total_g, consumed_g} is in the body, we read the
    # other from the existing log so update_meal_ingredients sees a complete
    # ratio (or both Nones, which it handles).
    has_ingredients = "ingredients" in data and data["ingredients"] is not None
    has_portion = "prepared_total_g" in data or "consumed_g" in data
    if has_ingredients or has_portion:
        prepared_in = data.get("prepared_total_g", log.prepared_total_g)
        consumed_in = data.get("consumed_g", log.consumed_g)
        await update_meal_ingredients(
            db,
            log,
            data["ingredients"] if has_ingredients else None,
            prepared_total_g=prepared_in,
            consumed_g=consumed_in,
        )
    await db.flush()
    await db.refresh(log)
    write_effect(EffectResource.fitness)
    await db.commit()
    return await _serialize_meal(db, log)


router.include_router(logs_router)
router.include_router(meals_router)
