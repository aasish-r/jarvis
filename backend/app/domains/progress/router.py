from datetime import date as Date
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as today_helper
from app.domains.progress.schemas import TransformationCalendarResponse
from app.domains.progress.service import (
    build_empty_transformation_calendar,
    build_transformation_calendar,
    resolve_selected_goal,
)

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("/transformation-calendar", response_model=TransformationCalendarResponse)
async def transformation_calendar_route(
    goal_id: str | None = Query(default=None),
    start: Date | None = Query(default=None),
    end: Date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await resolve_selected_goal(db, current_user.id, goal_id=goal_id)
    if goal is None:
        return await build_empty_transformation_calendar(start, end)
    if start is None or end is None:
        today = await today_helper(db, current_user.id)
        start = Date(today.year, today.month, 1)
        if today.month == 12:
            end = Date(today.year, 12, 31)
        else:
            end = Date(today.year, today.month + 1, 1) - timedelta(days=1)
    return await build_transformation_calendar(
        db,
        current_user.id,
        goal=goal,
        start=start,
        end=end,
    )
