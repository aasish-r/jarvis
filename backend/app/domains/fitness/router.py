import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.fitness.schemas import FitnessCreate, FitnessResponse, FitnessUpdate
from app.domains.fitness.service import (
    create_fitness_log,
    delete_fitness_log,
    get_fitness_log,
    list_fitness_logs,
    update_fitness_log,
)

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
    updated = await update_fitness_log(db, log, req.model_dump(exclude_unset=True))
    return FitnessResponse.model_validate(updated)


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
    await delete_fitness_log(db, log)
    return {"ok": True}
