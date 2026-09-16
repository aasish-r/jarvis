from datetime import date, timedelta
from statistics import median

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.effects import emit_effect
from app.core.models import User
from app.domains.health.access import resolve_period_profile
from app.domains.health.models import MenstrualCycle
from app.domains.health_connect.models import HealthConnectSync
from app.domains.health_connect.schemas import HealthConnectSyncRequest
from app.domains.health_connect.service import sync_health_connect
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
    sync = await db.get(HealthConnectSync, current_user.id)
    return {
        "connected": bool(sync and sync.disconnected_at is None),
        "last_synced_at": sync.last_synced_at if sync else None,
        "categories": ["periods", "steps", "workouts"],
    }


@router.post("/disconnect")
async def disconnect_route(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    sync = await db.get(HealthConnectSync, current_user.id)
    if sync is None:
        sync = HealthConnectSync(user_id=current_user.id)
        db.add(sync)
    if sync:
        from datetime import datetime

        sync.disconnected_at = datetime.now()
        await db.flush()
    emit_effect("health")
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
        owner = await resolve_period_profile(db, current_user.id, profile_user_id, "view")
    except LookupError:
        raise HTTPException(status_code=404, detail="Health profile not found") from None
    history = (
        (
            await db.execute(
                select(MenstrualCycle)
                .where(MenstrualCycle.user_id == owner.id)
                .order_by(MenstrualCycle.start_date)
            )
        )
        .scalars()
        .all()
    )
    cycles = (
        (
            await db.execute(
                select(MenstrualCycle)
                .where(MenstrualCycle.user_id == owner.id, MenstrualCycle.start_date <= date_to)
                .where(MenstrualCycle.end_date.is_(None) | (MenstrualCycle.end_date >= date_from))
                .order_by(MenstrualCycle.start_date)
            )
        )
        .scalars()
        .all()
    )
    recorded = [{"start_date": row.start_date, "end_date": row.end_date} for row in cycles]
    starts = [row.start_date for row in history]
    estimate = None
    if len(starts) >= 2:
        recent_starts = starts[-7:]
        interval = round(
            median(
                (later - earlier).days
                for earlier, later in zip(recent_starts[:-1], recent_starts[1:], strict=True)
            )
        )
        durations = [
            (row.end_date - row.start_date).days + 1 for row in history[-7:] if row.end_date
        ]
        expected = starts[-1] + timedelta(days=interval)
        estimate = {
            "start_date": expected,
            "end_date": expected + timedelta(days=round(median(durations)) - 1)
            if durations
            else None,
            "late_days": max(0, (date.today() - expected).days),
        }
    return {"recorded": recorded, "estimate": estimate}
