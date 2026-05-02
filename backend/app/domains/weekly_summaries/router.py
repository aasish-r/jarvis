import logging
from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.weekly_summaries.schemas import GenerateRequest, WeeklySummaryResponse
from app.domains.weekly_summaries.service import generate, get_by_week, get_latest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/weekly-summary", tags=["weekly-summary"])


@router.get("/latest", response_model=WeeklySummaryResponse)
async def get_latest_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_latest(db, current_user.id)
    if not summary:
        logger.info("Weekly summary not found user=%s", current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No summaries found")
    return WeeklySummaryResponse.model_validate(summary)


@router.get("", response_model=WeeklySummaryResponse)
async def get_by_week_route(
    week: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await get_by_week(db, current_user.id, week)
    if not summary:
        logger.info("Weekly summary not found week=%s user=%s", week, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Summary not found")
    return WeeklySummaryResponse.model_validate(summary)


@router.post("/generate", response_model=WeeklySummaryResponse)
async def generate_route(
    req: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await generate(db, current_user.id, req.week_start)
    return WeeklySummaryResponse.model_validate(summary)
