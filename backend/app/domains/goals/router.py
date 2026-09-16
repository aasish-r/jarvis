import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.goals.progress_service import create_progress, list_progress
from app.domains.goals.schemas import (
    GoalCreate,
    GoalProgressCreate,
    GoalProgressResponse,
    GoalResponse,
    GoalStatusUpdate,
    GoalUpdate,
)
from app.domains.goals.service import (
    create_goal,
    delete_goal,
    get_goal,
    list_goals,
    update_goal,
    update_goal_status,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/goals", tags=["goals"])


@router.get("", response_model=list[GoalResponse])
async def list_goals_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goals = await list_goals(db, current_user.id)
    return [GoalResponse.model_validate(g) for g in goals]


@router.post("", response_model=GoalResponse)
async def create_goal_route(
    req: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        goal = await create_goal(db, current_user.id, req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return GoalResponse.model_validate(goal)


@router.get("/{goal_id}", response_model=GoalResponse)
async def get_goal_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        logger.info("Goal not found id=%s user=%s", goal_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    return GoalResponse.model_validate(goal)


@router.patch("/{goal_id}", response_model=GoalResponse)
async def update_goal_route(
    goal_id: str,
    req: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        logger.info("Goal not found id=%s user=%s", goal_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    try:
        updated = await update_goal(db, goal, req.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    await db.commit()
    return GoalResponse.model_validate(updated)


@router.delete("/{goal_id}")
async def delete_goal_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        logger.info("Goal not found id=%s user=%s", goal_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    await delete_goal(db, goal)
    await db.commit()
    return {"ok": True}


@router.patch("/{goal_id}/status", response_model=GoalResponse)
async def update_goal_status_route(
    goal_id: str,
    req: GoalStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    updated = await update_goal_status(db, goal, req.status)
    await db.commit()
    return GoalResponse.model_validate(updated)


@router.get("/{goal_id}/progress", response_model=list[GoalProgressResponse])
async def list_progress_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    entries = await list_progress(db, current_user.id, goal_id)
    return [GoalProgressResponse.model_validate(e) for e in entries]


@router.post("/{goal_id}/progress", response_model=GoalProgressResponse)
async def create_progress_route(
    goal_id: str,
    req: GoalProgressCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    entry = await create_progress(db, current_user.id, goal_id, req.model_dump())
    await db.commit()
    return GoalProgressResponse.model_validate(entry)
