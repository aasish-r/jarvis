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


async def preview_calories_from_parsed(
    db: AsyncSession,
    user_id: str,
    parsed_data: dict,
) -> dict:
    """Compute a table-only calorie preview to embed in suggestion.parsed_data.

    Skips the AI fallback to keep capture fast — the AI call happens at
    materialization time. Returns the parsed_data dict augmented with
    calories_burned / met_value / calorie_source (all may be None).
    """
    from sqlalchemy import select

    from app.domains.fitness.met_models import ExerciseMetValue
    from app.domains.fitness.met_service import _normalize
    from app.domains.fitness.weight_service import get_current_weight_kg

    out = dict(parsed_data)
    duration = parsed_data.get("duration_minutes")
    name = parsed_data.get("exercise_name") or parsed_data.get("log_type") or ""
    if not duration or duration <= 0 or not name:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    weight_kg = await get_current_weight_kg(db, user_id)
    if weight_kg is None:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    row = (
        await db.execute(
            select(ExerciseMetValue).where(ExerciseMetValue.exercise_key == _normalize(name))
        )
    ).scalar_one_or_none()
    if row is None:
        out["calories_burned"] = None
        out["met_value"] = None
        out["calorie_source"] = None
        return out

    source = "table" if row.source == "seed" else "ai_cached"
    out["calories_burned"] = round(row.met * weight_kg * (duration / 60.0), 1)
    out["met_value"] = row.met
    out["calorie_source"] = source
    return out
