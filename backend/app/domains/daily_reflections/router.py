from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.daily_reflections.schemas import DailyReflectionResponse
from app.domains.daily_reflections.service import get_by_day

router = APIRouter(prefix="/api/daily-reflections", tags=["daily-reflections"])


@router.get("", response_model=DailyReflectionResponse)
async def get_daily_reflection(
    date_: date = Query(..., alias="date"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reflection = await get_by_day(db, current_user.id, date_)
    if reflection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reflection not found")
    return DailyReflectionResponse.model_validate(reflection)
