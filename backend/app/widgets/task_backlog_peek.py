import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "task_backlog_peek", user_id)
    today_d = await today(db, user_id)

    unscheduled = await db.execute(
        select(func.count()).where(Task.user_id == user_id, Task.status == "confirmed")
    )
    unscheduled_count = unscheduled.scalar() or 0

    overdue = await db.execute(
        select(func.count()).where(
            Task.user_id == user_id,
            Task.status == "scheduled",
            Task.scheduled_date < today_d,
        )
    )
    overdue_count = overdue.scalar() or 0

    oldest_overdue = None
    if overdue_count > 0:
        result = await db.execute(
            select(Task)
            .where(
                Task.user_id == user_id,
                Task.status == "scheduled",
                Task.scheduled_date < today_d,
            )
            .order_by(Task.scheduled_date.asc())
            .limit(1)
        )
        task = result.scalar_one_or_none()
        if task:
            days = (today_d - task.scheduled_date).days
            oldest_overdue = {"title": task.title, "days_overdue": days}

    return {
        "unscheduled": unscheduled_count,
        "overdue": overdue_count,
        "oldest_overdue": oldest_overdue,
    }
