from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task


async def list_tasks(db: AsyncSession, user_id: str, status: Optional[str] = None, priority: Optional[int] = None) -> list[Task]:
    query = select(Task).where(Task.user_id == user_id)
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Optional[Task]:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    return result.scalar_one_or_none()


async def create_task(db: AsyncSession, user_id: str, data: dict) -> Task:
    task = Task(user_id=user_id, **data)
    db.add(task)
    await db.flush()
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    for key, value in data.items():
        setattr(task, key, value)
    await db.flush()
    await db.refresh(task)
    return task


async def delete_task(db: AsyncSession, task: Task) -> None:
    await db.delete(task)
    await db.flush()