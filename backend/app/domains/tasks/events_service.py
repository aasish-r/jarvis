import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task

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
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id)
        .order_by(TaskEvent.created_at.asc())
    )
    return list(result.scalars().all())


async def get_deferral_stats(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.deferred_count > 0)
        .order_by(Task.deferred_count.desc())
    )
    deferred_tasks = list(result.scalars().all())
    total = sum(t.deferred_count for t in deferred_tasks)
    most_deferred = deferred_tasks[0] if deferred_tasks else None
    return {
        "total_deferrals": total,
        "tasks_deferred": len(deferred_tasks),
        "most_deferred_task": {
            "id": most_deferred.id,
            "title": most_deferred.title,
            "count": most_deferred.deferred_count,
        }
        if most_deferred
        else None,
    }
