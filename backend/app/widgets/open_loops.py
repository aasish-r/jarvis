import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "open_loops", user_id)
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.status.in_(["confirmed", "pending_review"]),
        )
        .order_by(Task.created_at.desc())
        .limit(10)
    )
    tasks = list(result.scalars().all())
    return {
        "tasks": [
            {"id": t.id, "title": t.title, "priority": t.priority, "goal_id": t.goal_id}
            for t in tasks
        ]
    }
