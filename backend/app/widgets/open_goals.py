import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "open_goals", user_id)
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today_d = await today(db, user_id)
    week_ago = today_d - timedelta(days=7)
    goal_data = []
    for goal in goals:
        count_result = await db.execute(
            select(func.count())
            .select_from(Task)
            .where(
                Task.user_id == user_id,
                Task.goal_id == goal.id,
                Task.status == "confirmed",
                Task.created_at >= str(week_ago),
            )
        )
        count = count_result.scalar() or 0
        goal_data.append(
            {
                "id": goal.id,
                "name": goal.name,
                "effort_this_week": count,
            }
        )
    return {"goals": goal_data}
