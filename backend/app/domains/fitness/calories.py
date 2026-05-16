"""Calorie estimation for workouts.

Single entry point: estimate_calories(). Both write paths (manual and
AI-suggestion materialization) call this. Estimates are frozen at log
time — never recomputed for unrelated edits.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_service import lookup_met
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import get_current_weight_kg

logger = logging.getLogger(__name__)


async def estimate_calories(
    db: AsyncSession,
    user_id: str,
    log: PhysicalFitnessLog,
) -> tuple[float | None, dict]:
    """Returns (calories_kcal, metadata).

    metadata always has "met" and "source"; when calories is None,
    "reason" is one of: "no_duration", "no_weight", "no_met".
    """
    if not log.duration_minutes or log.duration_minutes <= 0:
        return None, {"met": None, "source": None, "reason": "no_duration"}

    weight_kg = await get_current_weight_kg(db, user_id)
    if weight_kg is None:
        return None, {"met": None, "source": None, "reason": "no_weight"}

    name = log.exercise_name or log.log_type or ""
    met, met_source = await lookup_met(db, name, user_id=user_id, source_id=log.source_id)
    if met is None:
        return None, {"met": None, "source": None, "reason": "no_met"}

    cals = round(met * weight_kg * (log.duration_minutes / 60.0), 1)
    return cals, {"met": met, "source": met_source}
