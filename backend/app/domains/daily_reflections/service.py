"""Generation and read of the once-a-day coach summary.

The coaching layer owns *what is worth saying*; this domain owns the persisted
row. ``digest_items`` is the day's coach-owned content (#185/#186), supplied by
``app.ai.coaching_digest`` as the same JSON the digest endpoint returns. Keeping
the snapshot here means the summary stays reproducible even after the signal
that prompted it has changed or expired.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.ai.narration import aggregate_day
from app.ai.prompts import daily_reflection_prompt
from app.ai.schemas import DailyReflectionResult
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.domains.daily_reflections.models import DailyReflection
from app.domains.settings.service import get_or_create


async def get_by_day(db: AsyncSession, user_id: str, day: date) -> DailyReflection | None:
    return await db.scalar(
        select(DailyReflection).where(
            DailyReflection.user_id == user_id, DailyReflection.date == day
        )
    )


async def get_latest(db: AsyncSession, user_id: str) -> DailyReflection | None:
    """The most recent stored reflection, if any (read-only; never generates)."""
    return await db.scalar(
        select(DailyReflection)
        .where(DailyReflection.user_id == user_id)
        .order_by(DailyReflection.date.desc())
        .limit(1)
    )


async def generate_if_missing(
    db: AsyncSession,
    user_id: str,
    local_date: date,
    user_name: str,
    *,
    digest_items: list[dict] | None = None,
    llm: LLMClient | None = None,
) -> DailyReflection:
    """Generate the day's summary once, including the coach's digest.

    ``digest_items`` is already-selected, already-worded content (see
    ``coaching/digest.py``); the prompt may reference those items and must not
    invent others. An existing row wins — the summary is immutable for a day so
    the narrative cannot drift under the user.
    """
    if existing := await get_by_day(db, user_id, local_date):
        return existing

    push_level = (await get_or_create(db, user_id)).push_level
    day_data = await aggregate_day(db, user_id, local_date)
    system, user_message = daily_reflection_prompt(
        user_name, push_level, day_data, digest_items=digest_items
    )
    client = llm or get_llm_client()
    result = await client.complete(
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
        digest_items=digest_items or [],
    )
    db.add(reflection)
    await db.flush()
    write_effect(EffectResource.journal)
    return reflection
