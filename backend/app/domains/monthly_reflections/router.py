from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.monthly_reflections.schemas import MonthlyReflectionResponse
from app.domains.monthly_reflections.service import get_by_month, list_history

router = APIRouter(prefix="/api/monthly-reflections", tags=["monthly-reflections"])


@router.get("/history", response_model=list[MonthlyReflectionResponse])
async def get_monthly_reflection_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_history(db, current_user.id)


@router.get("", response_model=MonthlyReflectionResponse)
async def get_monthly_reflection(
    month_start: date = Query(..., alias="month"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reflection = await get_by_month(db, current_user.id, month_start)
    if reflection is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reflection not found")
    return reflection
