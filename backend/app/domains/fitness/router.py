import logging
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.fitness.capture import capture_text
from app.domains.fitness.charts import deficit_chart, kcal_chart, weight_chart, workout_heatmap
from app.domains.fitness.dashboard import build_dashboard
from app.domains.fitness.milestones import list_milestones
from app.domains.fitness.schemas import (
    CaptureSuggestion,
    FitnessCaptureRequest,
    FitnessCaptureResponse,
    FitnessCreate,
    FitnessResponse,
    FitnessUpdate,
    WeightLogCreate,
    WeightLogResponse,
)
from app.domains.fitness.service import (
    create_fitness_log,
    delete_fitness_log,
    get_fitness_log,
    list_fitness_logs,
    update_fitness_log,
)
from app.domains.fitness.weight_service import upsert_weight, validate_weight
from app.domains.foods.models import MealIngredient
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.schemas import (
    MealIngredientItem,
    MealPatchRequest,
    NutritionLogWithIngredients,
)
from app.domains.nutrition.service import update_meal_ingredients

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/fitness", tags=["fitness"])


@router.get("/logs", response_model=list[FitnessResponse])
async def list_fitness_logs_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logs = await list_fitness_logs(db, current_user.id)
    return [FitnessResponse.model_validate(log) for log in logs]


@router.post("/logs", response_model=FitnessResponse)
async def create_fitness_log_route(
    req: FitnessCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await create_fitness_log(db, current_user.id, req.model_dump(exclude_unset=True))
    return FitnessResponse.model_validate(log)


@router.get("/logs/{log_id}", response_model=FitnessResponse)
async def get_fitness_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_fitness_log(db, current_user.id, log_id)
    if not log:
        logger.info("Fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fitness log not found")
    return FitnessResponse.model_validate(log)


@router.patch("/logs/{log_id}", response_model=FitnessResponse)
async def update_fitness_log_route(
    log_id: str,
    req: FitnessUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_fitness_log(db, current_user.id, log_id)
    if not log:
        logger.info("Fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fitness log not found")
    if log.source_kind == "health_connect":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Imported workouts cannot be edited"
        )
    updated = await update_fitness_log(db, log, req.model_dump(exclude_unset=True))
    return FitnessResponse.model_validate(updated)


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
        notes=log.notes,
        status=log.status,
        ingredients=[MealIngredientItem.model_validate(r, from_attributes=True) for r in rows],
    )


@router.patch("/meals/{meal_id}", response_model=NutritionLogWithIngredients)
async def patch_meal_route(
    meal_id: str,
    req: MealPatchRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = (
        await db.execute(
            select(NutritionLog).where(
                NutritionLog.id == meal_id, NutritionLog.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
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
    return await _serialize_meal(db, log)


@router.get("/weight")
async def weight_chart_route(
    window: str = Query("30d", pattern="^(30d|90d|1y)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await weight_chart(db, current_user.id, window, date_type.today())


@router.get("/kcal")
async def kcal_chart_route(
    window: str = Query("7d", pattern="^(7d|30d|90d)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await kcal_chart(db, current_user.id, window, date_type.today())


@router.get("/deficit")
async def deficit_chart_route(
    window: str = Query("7d", pattern="^(7d|30d|90d)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await deficit_chart(db, current_user.id, window, date_type.today())


@router.get("/workouts/heatmap")
async def heatmap_route(
    weeks: int = Query(12, ge=1, le=26),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await workout_heatmap(db, current_user.id, weeks, date_type.today())


@router.get("/milestones")
async def milestones_route(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"milestones": await list_milestones(db, current_user.id, limit)}


@router.get("/meals")
async def meals_route(
    date: date_type = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == current_user.id,
                    NutritionLog.date == date,
                    NutritionLog.status == "confirmed",
                )
            )
        )
        .scalars()
        .all()
    )
    meals = []
    for log in rows:
        meals.append(await _serialize_meal(db, log))
    return {"meals": meals}


@router.get("/dashboard")
async def dashboard_route(
    date: date_type = Query(..., description="YYYY-MM-DD"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_dashboard(db, current_user.id, date)


@router.post("/capture", response_model=FitnessCaptureResponse)
async def capture_route(
    req: FitnessCaptureRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not req.text.strip():
        raise HTTPException(
            status_code=422,
            detail={"error": "validation_error", "message": "text is required"},
        )
    try:
        out = await capture_text(
            db,
            current_user.id,
            req.text,
            req.source_type,
            req.date,
        )
    except Exception as exc:
        logger.exception("capture failed user=%s", current_user.id)
        raise HTTPException(
            status_code=500,
            detail={"error": "extraction_failed", "message": str(exc)},
        ) from exc
    return FitnessCaptureResponse(
        input_source_id=out["input_source"].id,
        suggestions=[CaptureSuggestion.model_validate(s) for s in out["suggestions"]],
        saved=out["saved"],
        resolution_issues=out["resolution_issues"],
    )


@router.post("/weight", response_model=WeightLogResponse)
async def post_weight_route(
    req: WeightLogCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    err = validate_weight(req.weight_kg)
    if err:
        raise HTTPException(
            status_code=422,
            detail={"error": "validation_error", "message": err},
        )
    log = await upsert_weight(
        db,
        current_user.id,
        req.weight_kg,
        req.date,
        notes=req.notes,
        replace_source=True,
    )
    return WeightLogResponse.model_validate(log)


@router.delete("/logs/{log_id}")
async def delete_fitness_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_fitness_log(db, current_user.id, log_id)
    if not log:
        logger.info("Fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fitness log not found")
    if log.source_kind == "health_connect":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Imported workouts cannot be deleted"
        )
    await delete_fitness_log(db, log)
    return {"ok": True}
