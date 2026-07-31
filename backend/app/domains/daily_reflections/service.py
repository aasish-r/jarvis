from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LiteLLMClient
from app.ai.narration import aggregate_day
from app.ai.prompts import daily_reflection_prompt
from app.ai.schemas import DailyReflectionResult
from app.config import settings
from app.domains.daily_reflections.models import DailyReflection
from app.domains.settings.service import get_or_create


async def get_by_day(db: AsyncSession, user_id: str, day: date) -> DailyReflection | None:
    return await db.scalar(
        select(DailyReflection).where(
            DailyReflection.user_id == user_id, DailyReflection.date == day
        )
    )


async def generate_if_missing(
    db: AsyncSession, user_id: str, local_date: date, user_name: str
) -> DailyReflection:
    if existing := await get_by_day(db, user_id, local_date):
        return existing

    push_level = (await get_or_create(db, user_id)).push_level
    day_data = await aggregate_day(db, user_id, local_date)
    system, user_message = daily_reflection_prompt(user_name, push_level, day_data)
    result = await LiteLLMClient(model=settings.llm_model, api_key=settings.llm_api_key).complete(
        user_message, response_model=DailyReflectionResult, system_prompt=system
    )
    await log_llm_call(
        db,
        user_id,
        "daily_reflection",
        f"day of {local_date}",
        result.model_dump(),
        settings.llm_model,
    )
    reflection = DailyReflection(
        user_id=user_id,
        date=local_date,
        narrative=result.narrative,
        reflection_question=result.reflection_question,
        push_level_used=push_level,
    )
    db.add(reflection)
    await db.flush()
    return reflection
