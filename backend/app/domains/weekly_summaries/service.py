import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LiteLLMClient
from app.ai.prompts import weekly_summary_prompt
from app.ai.schemas import WeeklySummaryResult
from app.config import settings
from app.core.models import InputSource
from app.domains.goals.models import Goal, GoalProgress
from app.domains.settings.service import get_or_create
from app.domains.weekly_summaries.models import WeeklySummary

logger = logging.getLogger(__name__)


async def get_by_week(db: AsyncSession, user_id: str, week_start: date) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary).where(
            WeeklySummary.user_id == user_id,
            WeeklySummary.week_start == week_start,
        )
    )
    return result.scalar_one_or_none()


async def get_latest(db: AsyncSession, user_id: str) -> WeeklySummary | None:
    result = await db.execute(
        select(WeeklySummary)
        .where(WeeklySummary.user_id == user_id)
        .order_by(WeeklySummary.week_start.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def generate(db: AsyncSession, user_id: str, week_start: date) -> WeeklySummary:
    logger.info("Generating weekly summary week=%s user=%s", week_start, user_id)
    week_end = week_start + timedelta(days=6)

    user_settings = await get_or_create(db, user_id)
    push_level = user_settings.push_level

    entries_result = await db.execute(
        select(InputSource)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= week_start,
            InputSource.date <= week_end,
        )
        .order_by(InputSource.date)
    )
    entries = list(entries_result.scalars().all())
    journal_entries = [{"date": str(e.date), "text": e.content} for e in entries]

    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    goals = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why}
        for g in goals_result.scalars().all()
    ]

    progress_result = await db.execute(
        select(GoalProgress)
        .where(
            GoalProgress.user_id == user_id,
            GoalProgress.date >= week_start,
            GoalProgress.date <= week_end,
        )
        .order_by(GoalProgress.date)
    )
    progress_entries = list(progress_result.scalars().all())
    goal_progress = [
        {"goal_id": p.goal_id, "note": p.note, "sentiment": p.sentiment, "date": str(p.date)}
        for p in progress_entries
    ]

    from app.core.auth.service import get_user_by_id

    user = await get_user_by_id(db, user_id)
    user_name = user.name if user else "there"

    llm = LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key)
    system, user_msg = weekly_summary_prompt(
        user_name, push_level, journal_entries, {"goal_progress": goal_progress}, goals
    )
    result = await llm.complete(user_msg, response_model=WeeklySummaryResult, system_prompt=system)

    await log_llm_call(
        db,
        user_id,
        "weekly_summary",
        f"week of {week_start}",
        result.model_dump(),
        settings.llm_model,
    )
    logger.info("Weekly summary generated week=%s user=%s", week_start, user_id)

    existing = await get_by_week(db, user_id, week_start)
    if existing:
        logger.info("Weekly summary updated (existing) week=%s", week_start)
        existing.narrative = result.narrative
        existing.patterns = result.patterns
        existing.wins = result.wins
        existing.promises = result.promises
        existing.reflection_question = result.reflection_question
        existing.push_level_used = push_level
        await db.flush()
        await db.refresh(existing)
        return existing

    summary = WeeklySummary(
        user_id=user_id,
        week_start=week_start,
        narrative=result.narrative,
        patterns=result.patterns,
        wins=result.wins,
        promises=result.promises,
        reflection_question=result.reflection_question,
        push_level_used=push_level,
    )
    db.add(summary)
    await db.flush()
    return summary
