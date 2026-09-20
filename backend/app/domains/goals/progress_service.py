from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.goals.models import GoalProgress


async def list_progress(db: AsyncSession, user_id: str, goal_id: str) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(GoalProgress.user_id == user_id, GoalProgress.goal_id == goal_id)
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def list_progress_since(db: AsyncSession, user_id: str, since: date) -> list[GoalProgress]:
    result = await db.execute(
        select(GoalProgress)
        .where(GoalProgress.user_id == user_id, GoalProgress.date >= since)
        .order_by(GoalProgress.date.desc())
    )
    return list(result.scalars().all())


async def create_progress(db: AsyncSession, user_id: str, goal_id: str, data: dict) -> GoalProgress:
    progress = GoalProgress(user_id=user_id, goal_id=goal_id, **data)
    db.add(progress)
    await db.flush()
    write_effect(EffectResource.goals)
    write_effect(EffectResource.progress)
    return progress
