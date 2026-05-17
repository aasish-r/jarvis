import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.nutrition.schemas import (
    NutritionCreate,
    NutritionResponse,
    NutritionSkipCreate,
    NutritionUpdate,
)
from app.domains.nutrition.service import (
    create_nutrition_log,
    create_skip,
    delete_nutrition_log,
    get_nutrition_log,
    list_nutrition_logs,
    update_nutrition_log,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/nutrition", tags=["nutrition"])


@router.get("/logs", response_model=list[NutritionResponse])
async def list_nutrition_logs_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logs = await list_nutrition_logs(db, current_user.id)
    return [NutritionResponse.model_validate(log) for log in logs]


@router.post("/logs", response_model=NutritionResponse)
async def create_nutrition_log_route(
    req: NutritionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await create_nutrition_log(db, current_user.id, req.model_dump(exclude_unset=True))
    return NutritionResponse.model_validate(log)


@router.post("/skips", response_model=NutritionResponse, status_code=status.HTTP_201_CREATED)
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
    return NutritionResponse.model_validate(log)


@router.get("/logs/{log_id}", response_model=NutritionResponse)
async def get_nutrition_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_nutrition_log(db, current_user.id, log_id)
    if not log:
        logger.info("Nutrition log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nutrition log not found")
    return NutritionResponse.model_validate(log)


@router.patch("/logs/{log_id}", response_model=NutritionResponse)
async def update_nutrition_log_route(
    log_id: str,
    req: NutritionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_nutrition_log(db, current_user.id, log_id)
    if not log:
        logger.info("Nutrition log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nutrition log not found")
    updated = await update_nutrition_log(db, log, req.model_dump(exclude_unset=True))
    return NutritionResponse.model_validate(updated)


@router.delete("/logs/{log_id}")
async def delete_nutrition_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_nutrition_log(db, current_user.id, log_id)
    if not log:
        logger.info("Nutrition log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nutrition log not found")
    await delete_nutrition_log(db, log)
    return {"ok": True}
