import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def list_tasks(
    db: AsyncSession, user_id: str, status: str | None = None, priority: int | None = None
) -> list[Task]:
    query = select(Task).where(Task.user_id == user_id)
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    result = await db.execute(query)
    tasks = list(result.scalars().all())
    logger.debug("Listed tasks user=%s status=%s count=%d", user_id, status, len(tasks))
    return tasks


async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    return result.scalar_one_or_none()


async def create_task(db: AsyncSession, user_id: str, data: dict) -> Task:
    task = Task(user_id=user_id, **data)
    db.add(task)
    await db.flush()
    logger.info("Task created id=%s user=%s", task.id, user_id)
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    for key, value in data.items():
        setattr(task, key, value)
    await db.flush()
    await db.refresh(task)
    logger.info("Task updated id=%s user=%s", task.id, task.user_id)
    return task


async def delete_task(db: AsyncSession, task: Task) -> None:
    logger.info("Task deleted id=%s user=%s", task.id, task.user_id)
    await db.delete(task)
    await db.flush()
