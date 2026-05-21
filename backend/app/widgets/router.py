import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.widgets import (
    body_today,
    jarvis_memory,
    momentum,
    open_goals,
    open_loops,
    patterns,
    related_entry,
    streak,
    task_backlog_peek,
    task_patterns,
    week_question,
    wellbeing_today,
    yesterday,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/widgets", tags=["widgets"])


@router.get("/yesterday")
async def yesterday_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await yesterday.fetch(db, current_user.id)


@router.get("/open-loops")
async def open_loops_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await open_loops.fetch(db, current_user.id)


@router.get("/patterns")
async def patterns_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await patterns.fetch(db, current_user.id)


@router.get("/body-today")
async def body_today_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await body_today.fetch(db, current_user.id)


@router.get("/open-goals")
async def open_goals_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await open_goals.fetch(db, current_user.id)


@router.get("/momentum")
async def momentum_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await momentum.fetch(db, current_user.id)


@router.get("/streak")
async def streak_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await streak.fetch(db, current_user.id)


@router.get("/week-question")
async def week_question_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await week_question.fetch(db, current_user.id)


@router.get("/related-entry")
async def related_entry_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await related_entry.fetch(db, current_user.id)


@router.get("/jarvis-memory")
async def jarvis_memory_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await jarvis_memory.fetch(db, current_user.id)


@router.get("/task-backlog-peek")
async def task_backlog_peek_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await task_backlog_peek.fetch(db, current_user.id)


@router.get("/task-patterns")
async def task_patterns_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await task_patterns.fetch(db, current_user.id)


@router.get("/wellbeing-today")
async def wellbeing_today_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await wellbeing_today.fetch(db, current_user.id)
