"""MET lookup for exercises. Table-first, AI fallback with cache write."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_models import ExerciseMetValue

logger = logging.getLogger(__name__)


def _normalize(name: str) -> str:
    return name.strip().lower()


async def lookup_met(
    db: AsyncSession,
    exercise_name: str,
    user_id: str,
    source_id: str | None = None,
) -> tuple[float | None, str | None]:
    """Returns (met, source) where source is 'table'|'ai_cached'|'ai_fallback'|None.

    On success, also caches AI-discovered values so future lookups hit the table.
    """
    key = _normalize(exercise_name)
    if not key:
        return None, None

    row = (await db.execute(
        select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == key)
    )).scalar_one_or_none()
    if row is not None:
        source = "table" if row.source == "seed" else "ai_cached"
        return row.met, source

    # AI fallback added in Task 8
    return None, None
