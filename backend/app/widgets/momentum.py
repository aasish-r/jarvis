import logging

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "momentum", user_id)
    result = await db.execute(select(Goal).where(Goal.user_id == user_id, Goal.status == "active"))
    goals = list(result.scalars().all())

    today = date.today()
    goal_data = []
    for goal in goals:
        weeks = []
        for w in range(4):
            week_start = today - timedelta(days=today.weekday() + 7 * w)
            week_end = week_start + timedelta(days=6)
            count_result = await db.execute(
                select(func.count())
                .select_from(Task)
                .where(
                    Task.user_id == user_id,
                    Task.goal_id == goal.id,
                    Task.status == "confirmed",
                    Task.created_at >= str(week_start),
                    Task.created_at <= str(week_end),
                )
            )
            weeks.append(count_result.scalar() or 0)
        goal_data.append({"id": goal.id, "name": goal.name, "weeks": list(reversed(weeks))})
    return {"goals": goal_data}
