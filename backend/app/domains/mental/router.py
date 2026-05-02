import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.mental.schemas import (
    MentalFitnessLogCreate,
    MentalFitnessLogResponse,
    MentalFitnessLogUpdate,
)
from app.domains.mental.service import (
    create_mental_log,
    delete_mental_log,
    get_mental_log,
    list_mental_logs,
    update_mental_log,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mental", tags=["mental"])


@router.get("/logs", response_model=list[MentalFitnessLogResponse])
async def list_mental_logs_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logs = await list_mental_logs(db, current_user.id)
    return [MentalFitnessLogResponse.model_validate(log) for log in logs]


@router.post("/logs", response_model=MentalFitnessLogResponse)
async def create_mental_log_route(
    req: MentalFitnessLogCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await create_mental_log(db, current_user.id, req.model_dump(exclude_unset=True))
    return MentalFitnessLogResponse.model_validate(log)


@router.get("/logs/{log_id}", response_model=MentalFitnessLogResponse)
async def get_mental_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    return MentalFitnessLogResponse.model_validate(log)


@router.patch("/logs/{log_id}", response_model=MentalFitnessLogResponse)
async def update_mental_log_route(
    log_id: str,
    req: MentalFitnessLogUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    updated = await update_mental_log(db, log, req.model_dump(exclude_unset=True))
    return MentalFitnessLogResponse.model_validate(updated)


@router.delete("/logs/{log_id}")
async def delete_mental_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_mental_log(db, current_user.id, log_id)
    if not log:
        logger.info("Mental fitness log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Mental fitness log not found"
        )
    await delete_mental_log(db, log)
    return {"ok": True}
