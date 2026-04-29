from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal


async def list_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    result = await db.execute(select(Goal).where(Goal.user_id == user_id))
    return list(result.scalars().all())


async def get_goal(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_goal(db: AsyncSession, user_id: str, data: dict) -> Goal:
    goal = Goal(user_id=user_id, **data)
    db.add(goal)
    await db.flush()
    return goal


async def update_goal(db: AsyncSession, goal: Goal, data: dict) -> Goal:
    for key, value in data.items():
        if key == "status" and value == "completed" and goal.status != "completed":
            goal.finished_at = datetime.now(timezone.utc)
        setattr(goal, key, value)
    await db.flush()
    await db.refresh(goal)
    return goal


async def delete_goal(db: AsyncSession, goal: Goal) -> None:
    await db.delete(goal)
    await db.flush()