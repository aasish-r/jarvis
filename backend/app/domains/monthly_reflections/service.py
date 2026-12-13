from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.ai.prompts import monthly_reflection_prompt
from app.ai.schemas import MonthlyReflectionResult
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.models import InputSource
from app.domains.goals.models import Goal, GoalProgress
from app.domains.monthly_reflections.models import MonthlyReflection
from app.domains.settings.service import get_or_create


async def get_by_month(
    db: AsyncSession, user_id: str, month_start: date
) -> MonthlyReflection | None:
    return await db.scalar(
        select(MonthlyReflection).where(
            MonthlyReflection.user_id == user_id,
            MonthlyReflection.month_start == month_start,
        )
    )


async def get_latest(db: AsyncSession, user_id: str) -> MonthlyReflection | None:
    """The most recent stored reflection, if any (read-only; never generates)."""
    return await db.scalar(
        select(MonthlyReflection)
        .where(MonthlyReflection.user_id == user_id)
        .order_by(MonthlyReflection.month_start.desc())
        .limit(1)
    )


async def list_history(db: AsyncSession, user_id: str) -> list[MonthlyReflection]:
    return list(
        (
            await db.scalars(
                select(MonthlyReflection)
                .where(MonthlyReflection.user_id == user_id)
                .order_by(MonthlyReflection.month_start.desc())
            )
        ).all()
    )


async def generate_if_missing(
    db: AsyncSession,
    user_id: str,
    month_start: date,
    user_name: str,
    *,
    llm: LLMClient | None = None,
) -> MonthlyReflection:
    if existing := await get_by_month(db, user_id, month_start):
        return existing

    user_settings = await get_or_create(db, user_id)
    month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    entries = list(
        (
            await db.scalars(
                select(InputSource)
                .where(
                    InputSource.user_id == user_id,
                    InputSource.type == "journal",
                    InputSource.date >= month_start,
                    InputSource.date <= month_end,
                )
                .order_by(InputSource.date)
            )
        ).all()
    )
    goals = list(
        (
            await db.scalars(
                select(Goal).where(
                    Goal.user_id == user_id, Goal.status == "active", Goal.deleted_at.is_(None)
                )
            )
        ).all()
    )
    progress = list(
        (
            await db.scalars(
                select(GoalProgress)
                .where(
                    GoalProgress.user_id == user_id,
                    GoalProgress.deleted_at.is_(None),
                    GoalProgress.date >= month_start,
                    GoalProgress.date <= month_end,
                )
                .order_by(GoalProgress.date)
            )
        ).all()
    )

    from app.domains.wellbeing.service import summary as wellbeing_summary

    wellbeing = await wellbeing_summary(db, user_id, month_start, month_end)
    system, user_message = monthly_reflection_prompt(
        user_name,
        user_settings.push_level,
        [{"date": str(entry.date), "text": entry.content} for entry in entries],
        {
            "goal_progress": [
                {
                    "goal_id": item.goal_id,
                    "note": item.note,
                    "date": str(item.date),
                }
                for item in progress
            ],
            "wellbeing": wellbeing,
        },
        [
            {"id": goal.id, "name": goal.name, "description": goal.description, "why": goal.why}
            for goal in goals
        ],
    )
    client = llm or get_llm_client()
    result = await client.complete(
        user_message, response_model=MonthlyReflectionResult, system_prompt=system
    )
    await log_llm_call(
        db,
        user_id,
        "monthly_reflection",
        f"month of {month_start}",
        result.model_dump(),
        settings.llm_model,
    )
    reflection = MonthlyReflection(
        user_id=user_id,
        month_start=month_start,
        narrative=result.narrative,
        reflection_question=result.reflection_question,
        push_level_used=user_settings.push_level,
    )
    db.add(reflection)
    await db.flush()
    write_effect(EffectResource.journal)
    return reflection
