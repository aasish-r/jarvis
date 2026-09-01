from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.periods import (
    cycle_range_context,
    delete_bleed_day,
    delete_cycle,
    list_bleed_days,
    start_cycle,
    update_cycle,
    upsert_bleed_day,
)
from app.domains.health.schemas import (
    BleedDayResponse,
    BleedDayUpsert,
    CycleRangeContext,
    MenstrualCycleCreate,
    MenstrualCycleResponse,
    MenstrualCycleUpdate,
)
from app.domains.profiles.models import UserProfile

router = APIRouter(prefix="/api/health/period", tags=["health"])


def _past_or_today(value: date) -> None:
    if value > date.today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Future dates cannot be recorded",
        )


async def _require_female_profile(db: AsyncSession, user_id: str) -> None:
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None or profile.sex_at_birth != "female":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Female profile required")


def _reject_shared_profile(profile_user_id: str | None) -> None:
    if profile_user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Health profile not found"
        )


@router.get("", response_model=list[BleedDayResponse])
async def list_bleed_days_route(
    date_from: date,
    date_to: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    return await list_bleed_days(db, current_user.id, date_from, date_to)


@router.put("/{bleed_date}", response_model=BleedDayResponse)
async def upsert_bleed_day_route(
    bleed_date: date,
    req: BleedDayUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    _past_or_today(bleed_date)
    if req.date != bleed_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Date mismatch"
        )
    return await upsert_bleed_day(db, current_user.id, req)


@router.delete("/{bleed_date}")
async def delete_bleed_day_route(
    bleed_date: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    await delete_bleed_day(db, current_user.id, bleed_date)
    return {"ok": True}


@router.get("/context", response_model=CycleRangeContext)
async def cycle_context_route(
    date_from: date,
    date_to: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    if date_to < date_from:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    return await cycle_range_context(db, current_user.id, date_from, date_to)


@router.post("/cycles", response_model=MenstrualCycleResponse)
async def start_cycle_route(
    req: MenstrualCycleCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    _past_or_today(req.start_date)
    return await start_cycle(db, current_user.id, req)


@router.put("/cycles/{start_date}", response_model=MenstrualCycleResponse)
async def end_cycle_route(
    start_date: date,
    req: MenstrualCycleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    _past_or_today(start_date)
    if req.end_date is not None:
        _past_or_today(req.end_date)
        if req.end_date < start_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="End date cannot be before start date",
            )
    try:
        return await update_cycle(db, current_user.id, start_date, req)
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Period not found"
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None


@router.delete("/cycles/{start_date}")
async def delete_cycle_route(
    start_date: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    profile_user_id: str | None = None,
):
    _reject_shared_profile(profile_user_id)
    await _require_female_profile(db, current_user.id)
    _past_or_today(start_date)
    await delete_cycle(db, current_user.id, start_date)
    return {"ok": True}
