from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.health.periods import delete_bleed_day, list_bleed_days, upsert_bleed_day
from app.domains.health.schemas import BleedDayResponse, BleedDayUpsert
from app.domains.profiles.models import UserProfile

router = APIRouter(prefix="/api/health/period", tags=["health"])


async def _require_female_profile(db: AsyncSession, user_id: str) -> None:
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is None or profile.sex_at_birth != "female":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Female profile required")


@router.get("", response_model=list[BleedDayResponse])
async def list_bleed_days_route(
    date_from: date,
    date_to: date,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_female_profile(db, current_user.id)
    return await list_bleed_days(db, current_user.id, date_from, date_to)


@router.put("/{bleed_date}", response_model=BleedDayResponse)
async def upsert_bleed_day_route(
    bleed_date: date,
    req: BleedDayUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_female_profile(db, current_user.id)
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
):
    await _require_female_profile(db, current_user.id)
    await delete_bleed_day(db, current_user.id, bleed_date)
    return {"ok": True}
