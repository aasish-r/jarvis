"""MET lookup for exercises. Table-first, AI fallback with cache write."""

import logging
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.domains.fitness.met_models import ExerciseMetValue

logger = logging.getLogger(__name__)

_MET_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")
_MET_MIN = 0.5
_MET_MAX = 20.0


def _normalize(name: str) -> str:
    return name.strip().lower()


async def lookup_met(
    db: AsyncSession,
    exercise_name: str,
    user_id: str,
    source_id: str | None = None,
    llm: LLMClient | None = None,
) -> tuple[float | None, str | None]:
    """Returns (met, source) where source is 'table'|'ai_cached'|'ai_fallback'|None.

    On success, also caches AI-discovered values so future lookups hit the table.
    """
    key = _normalize(exercise_name)
    if not key:
        return None, None

    row = (
        await db.execute(select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == key))
    ).scalar_one_or_none()
    if row is not None:
        source = "table" if row.source == "seed" else "ai_cached"
        return row.met, source

    # AI fallback
    prompt = (
        f"Return only a single decimal number representing the MET "
        f"(metabolic equivalent of task) value for this exercise: {exercise_name}. "
        "Reply with just the number, no units, no explanation."
    )
    llm = llm or get_llm_client(model=settings.extraction_model)
    try:
        raw = await llm.complete(prompt, temperature=0.0)
    except Exception:
        logger.warning("MET AI fallback failed exercise=%r", exercise_name, exc_info=True)
        return None, None

    m = _MET_RE.match(str(raw))
    if not m:
        logger.warning("MET AI fallback unparseable exercise=%r raw=%r", exercise_name, raw)
        return None, None
    met = float(m.group(1))
    if met < _MET_MIN or met > _MET_MAX:
        logger.warning("MET AI fallback out of range exercise=%r met=%s", exercise_name, met)
        return None, None

    db.add(ExerciseMetValue(exercise_key=key, met=met, source="ai"))
    await db.flush()
    await log_llm_call(
        db=db,
        user_id=user_id,
        action_type="met_lookup",
        input_summary=f"exercise={exercise_name}",
        output_data={"met": met, "key": key},
        model_used=settings.extraction_model,
        source_id=source_id,
    )
    return met, "ai_fallback"
