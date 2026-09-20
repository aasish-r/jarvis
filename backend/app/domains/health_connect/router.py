from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health_connect.schemas import HealthConnectSyncRequest
from app.domains.health_connect.service import (
    disconnect_health_connect,
    get_sync_status,
    period_rail,
    sync_health_connect,
)
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.models import WellbeingDevice

router = APIRouter(prefix="/api/health-connect", tags=["health-connect"])


@router.post("/sync")
async def sync_route(
    request: HealthConnectSyncRequest,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    try:
        await sync_health_connect(db, device.user_id, request)
    except ValueError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if str(exc) == "Health Connect is disconnected"
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            ),
            detail=str(exc),
        ) from None
    await db.commit()
    return {"ok": True, "cursor": request.cursor}


@router.get("/status")
async def status_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await get_sync_status(db, current_user.id)


@router.post("/disconnect")
async def disconnect_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    await disconnect_health_connect(db, current_user.id)
    await db.commit()
    return {"ok": True}


@router.get("/rail")
async def rail_route(
    date_from: date,
    date_to: date,
    profile_user_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if date_to < date_from:
        raise HTTPException(status_code=422, detail="Invalid date range")
    try:
        return await period_rail(db, current_user.id, profile_user_id, date_from, date_to)
    except LookupError:
        raise HTTPException(status_code=404, detail="Health profile not found") from None
