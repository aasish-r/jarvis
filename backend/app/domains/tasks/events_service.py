import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.events_models import TaskEvent

logger = logging.getLogger(__name__)


async def log_event(
    db: AsyncSession,
    task_id: str,
    user_id: str,
    from_status: str,
    to_status: str,
    reason: str | None = None,
    metadata: dict | None = None,
) -> TaskEvent:
    event = TaskEvent(
        task_id=task_id,
        user_id=user_id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
        metadata_json=metadata,
    )
    db.add(event)
    await db.flush()
    logger.info("Task event logged task=%s %s→%s user=%s", task_id, from_status, to_status, user_id)
    await db.refresh(event)
    return event


async def list_events_for_task(db: AsyncSession, task_id: str) -> list[TaskEvent]:
    result = await db.execute(
        select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.created_at.asc())
    )
    return list(result.scalars().all())
