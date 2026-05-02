import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.sleep.schemas import SleepLogCreate, SleepLogResponse, SleepLogUpdate
from app.domains.sleep.service import (
    create_sleep_log,
    delete_sleep_log,
    get_sleep_log,
    list_sleep_logs,
    update_sleep_log,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sleep", tags=["sleep"])


@router.get("/logs", response_model=list[SleepLogResponse])
async def list_sleep_logs_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logs = await list_sleep_logs(db, current_user.id)
    return [SleepLogResponse.model_validate(log) for log in logs]


@router.post("/logs", response_model=SleepLogResponse)
async def create_sleep_log_route(
    req: SleepLogCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await create_sleep_log(db, current_user.id, req.model_dump(exclude_unset=True))
    return SleepLogResponse.model_validate(log)


@router.get("/logs/{log_id}", response_model=SleepLogResponse)
async def get_sleep_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_sleep_log(db, current_user.id, log_id)
    if not log:
        logger.info("Sleep log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sleep log not found")
    return SleepLogResponse.model_validate(log)


@router.patch("/logs/{log_id}", response_model=SleepLogResponse)
async def update_sleep_log_route(
    log_id: str,
    req: SleepLogUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_sleep_log(db, current_user.id, log_id)
    if not log:
        logger.info("Sleep log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sleep log not found")
    updated = await update_sleep_log(db, log, req.model_dump(exclude_unset=True))
    return SleepLogResponse.model_validate(updated)


@router.delete("/logs/{log_id}")
async def delete_sleep_log_route(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    log = await get_sleep_log(db, current_user.id, log_id)
    if not log:
        logger.info("Sleep log not found id=%s user=%s", log_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sleep log not found")
    await delete_sleep_log(db, log)
    return {"ok": True}
