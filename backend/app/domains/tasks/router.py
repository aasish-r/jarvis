import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.tasks.schemas import TaskCreate, TaskResponse, TaskUpdate
from app.domains.tasks.service import create_task, delete_task, get_task, list_tasks, update_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskResponse])
async def list_tasks_route(
    status: Annotated[str | None, Query()] = None,
    priority: Annotated[int | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug("List tasks status=%s priority=%s user=%s", status, priority, current_user.id)
    tasks = await list_tasks(db, current_user.id, status=status, priority=priority)
    return [TaskResponse.model_validate(t) for t in tasks]


@router.post("", response_model=TaskResponse)
async def create_task_route(
    req: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await create_task(db, current_user.id, req.model_dump(exclude_unset=True))
    return TaskResponse.model_validate(task)


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        logger.info("Task not found id=%s user=%s", task_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.patch("/{task_id}", response_model=TaskResponse)
async def update_task_route(
    task_id: str,
    req: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        logger.info("Task not found id=%s user=%s", task_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    updated = await update_task(db, task, req.model_dump(exclude_unset=True))
    return TaskResponse.model_validate(updated)


@router.delete("/{task_id}")
async def delete_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        logger.info("Task not found id=%s user=%s", task_id, current_user.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await delete_task(db, task)
    return {"ok": True}
