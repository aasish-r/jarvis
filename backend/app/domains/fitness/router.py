import logging
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as user_today
from app.domains.fitness.capture import capture_text
from app.domains.fitness.charts import deficit_chart, kcal_chart, weight_chart, workout_heatmap
from app.domains.fitness.dashboard import build_dashboard
from app.domains.fitness.days import list_days_with_data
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
    await db.commit()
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
    await db.commit()
    return FitnessResponse.model_validate(updated)


@router.get("/weight")
async def weight_chart_route(
    window: str = Query("30d", pattern="^(30d|90d|1y)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await weight_chart(db, current_user.id, window, await user_today(db, current_user.id))


@router.get("/kcal")
async def kcal_chart_route(
    window: str = Query("7d", pattern="^(7d|30d|90d)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await kcal_chart(db, current_user.id, window, await user_today(db, current_user.id))


@router.get("/deficit")
async def deficit_chart_route(
    window: str = Query("7d", pattern="^(7d|30d|90d)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await deficit_chart(db, current_user.id, window, await user_today(db, current_user.id))


@router.get("/workouts/heatmap")
async def heatmap_route(
    weeks: int = Query(12, ge=1, le=26),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await workout_heatmap(db, current_user.id, weeks, await user_today(db, current_user.id))


@router.get("/days")
async def days_route(
    from_: date_type = Query(..., alias="from"),
    to: date_type = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if from_ > to:
        raise HTTPException(
            status_code=422,
            detail={"error": "validation_error", "message": "from must be on or before to"},
        )
    if (to - from_).days > 366:
        raise HTTPException(
            status_code=422,
            detail={"error": "validation_error", "message": "range must be 366 days or fewer"},
        )
    return {"days": await list_days_with_data(db, current_user.id, from_, to)}


@router.get("/milestones")
async def milestones_route(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"milestones": await list_milestones(db, current_user.id, limit)}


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
    await db.commit()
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
    await db.commit()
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
    await db.commit()
    return {"ok": True}
