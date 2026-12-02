from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.progress.schemas import GoalHistoryResponse
from app.domains.progress.service import (
    GoalNotFoundError,
    InvalidWindowError,
    build_goal_history,
)

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("/goal-history", response_model=GoalHistoryResponse)
async def goal_history_route(
    goal_id: str = Query(...),
    start: Date | None = Query(default=None),
    end: Date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await build_goal_history(db, current_user.id, goal_id=goal_id, start=start, end=end)
    except GoalNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found") from e
    except InvalidWindowError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
