import logging
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.goals.aggregation import list_goal_commitments
from app.domains.goals.progress_service import (
    create_progress,
    delete_progress,
    list_progress,
    restore_progress,
)
from app.domains.goals.schemas import (
    GoalCommitment,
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
    restore_goal,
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
    # One batched week read for the page (and anything else reading the list):
    # a commitment is a view over goal-linked repeating tasks, no extra store.
    today_d = await today_helper(db, current_user.id)
    week_start, week_end = week_span(today_d)
    entries = await list_goal_commitments(
        db,
        current_user.id,
        [goal.id for goal in goals],
        week_start=week_start,
        week_end=week_end,
        today=today_d,
    )
    commitments_by_goal: dict[str, list[GoalCommitment]] = defaultdict(list)
    for entry in entries:
        commitments_by_goal[entry["goal_id"]].append(GoalCommitment.model_validate(entry))

    responses: list[GoalResponse] = []
    for goal in goals:
        response = GoalResponse.model_validate(goal)
        response.commitments = commitments_by_goal.get(goal.id, [])
        responses.append(response)
    return responses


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


@router.post("/{goal_id}/restore", response_model=GoalResponse)
async def restore_goal_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Undo a goal delete: the goal returns with its progress notes and linked tasks."""
    goal = await restore_goal(db, current_user.id, goal_id)
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    await db.commit()
    return GoalResponse.model_validate(goal)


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


@router.delete("/{goal_id}/progress/{progress_id}")
async def delete_progress_route(
    goal_id: str,
    progress_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await delete_progress(db, current_user.id, goal_id, progress_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Progress note not found")
    await db.commit()
    return {"ok": True}


@router.post("/{goal_id}/progress/{progress_id}/restore", response_model=GoalProgressResponse)
async def restore_progress_route(
    goal_id: str,
    progress_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await restore_progress(db, current_user.id, goal_id, progress_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Progress note not found")
    await db.commit()
    return GoalProgressResponse.model_validate(entry)
