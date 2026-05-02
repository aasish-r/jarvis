import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal

logger = logging.getLogger(__name__)


async def list_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    result = await db.execute(select(Goal).where(Goal.user_id == user_id))
    goals = list(result.scalars().all())
    logger.debug("Listed goals user=%s count=%d", user_id, len(goals))
    return goals


async def get_goal(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
    return result.scalar_one_or_none()


async def create_goal(db: AsyncSession, user_id: str, data: dict) -> Goal:
    goal = Goal(user_id=user_id, **data)
    db.add(goal)
    await db.flush()
    logger.info("Goal created id=%s user=%s", goal.id, user_id)
    return goal


async def update_goal(db: AsyncSession, goal: Goal, data: dict) -> Goal:
    for key, value in data.items():
        if key == "status" and value == "completed" and goal.status != "completed":
            goal.finished_at = datetime.now(UTC)
        setattr(goal, key, value)
    await db.flush()
    await db.refresh(goal)
    logger.info("Goal updated id=%s user=%s", goal.id, goal.user_id)
    return goal


async def update_goal_status(db: AsyncSession, goal: Goal, new_status: str) -> Goal:
    goal.status = new_status
    if new_status == "completed":
        goal.finished_at = datetime.now(UTC)
    elif goal.finished_at and new_status != "completed":
        goal.finished_at = None
    await db.flush()
    await db.refresh(goal)
    logger.info("Goal status updated id=%s status=%s user=%s", goal.id, new_status, goal.user_id)
    return goal


async def delete_goal(db: AsyncSession, goal: Goal) -> None:
    logger.info("Goal deleted id=%s user=%s", goal.id, goal.user_id)
    await db.delete(goal)
    await db.flush()
