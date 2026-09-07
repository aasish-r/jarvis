"""Calorie estimation for workouts.

Single entry point: estimate_calories(). Both write paths (manual and
AI-suggestion materialization) call this. Estimates are frozen at log
time — never recomputed for unrelated edits.
"""

import logging
from collections.abc import Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_service import lookup_met
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_service import get_current_weight_kg

logger = logging.getLogger(__name__)

# Tudor-Locke 100 spm threshold for moderate-intensity walking.
WALKING_STEPS_PER_MINUTE = 100
STEP_CALORIES_KCAL = 0.04

_STEP_UNITS = {"steps", "step"}


def credited_activity_burn(
    active_calories_burned: float | None,
    workouts: Iterable[PhysicalFitnessLog],
    steps: int | None = None,
) -> float:
    """Use Health Connect's total, or its step estimate, plus Jarvis-only workouts."""
    health_connect_burn = (
        active_calories_burned
        if active_calories_burned is not None
        else (steps or 0) * STEP_CALORIES_KCAL
    )
    return health_connect_burn + sum(
        (workout.calories_burned or 0)
        for workout in workouts
        if active_calories_burned is None or workout.source_kind != "health_connect"
    )


def _derived_duration_from_steps(
    duration_minutes: int | None,
    value: float | None,
    unit: str | None,
) -> int | None:
    """Derive duration when the user logged steps but not minutes.

    Returns None unless duration_minutes is missing AND unit is a step
    unit AND value is positive.
    """
    if duration_minutes and duration_minutes > 0:
        return None
    if not value or value <= 0:
        return None
    if not unit or unit.strip().lower() not in _STEP_UNITS:
        return None
    return max(1, round(value / WALKING_STEPS_PER_MINUTE))


async def estimate_calories(
    db: AsyncSession,
    user_id: str,
    log: PhysicalFitnessLog,
) -> tuple[float | None, dict]:
    """Returns (calories_kcal, metadata).

    metadata always has "met" and "source"; when calories is None,
    "reason" is one of: "no_duration", "no_weight", "no_met".
    """
    duration_minutes = log.duration_minutes
    derived = _derived_duration_from_steps(duration_minutes, log.value, log.unit)
    duration_source = None
    if derived is not None:
        duration_minutes = derived
        duration_source = "steps_derived"

    if not duration_minutes or duration_minutes <= 0:
        return None, {"met": None, "source": None, "reason": "no_duration"}

    weight_kg = await get_current_weight_kg(db, user_id)
    if weight_kg is None:
        return None, {"met": None, "source": None, "reason": "no_weight"}

    name = log.exercise_name or log.log_type or ""
    met, met_source = await lookup_met(db, name, user_id=user_id, source_id=log.source_id)
    if met is None:
        return None, {"met": None, "source": None, "reason": "no_met"}

    cals = round(met * weight_kg * (duration_minutes / 60.0), 1)
    source = duration_source or met_source
    return cals, {"met": met, "source": source}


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
    user_kcal = parsed_data.get("calories_burned_user_declared")
    if user_kcal is not None:
        out = dict(parsed_data)
        out["calories_burned"] = float(user_kcal)
        out["met_value"] = None
        out["calorie_source"] = "user_declared"
        return out

    from sqlalchemy import select

    from app.domains.fitness.met_models import ExerciseMetValue
    from app.domains.fitness.met_service import _normalize
    from app.domains.fitness.weight_service import get_current_weight_kg

    out = dict(parsed_data)
    duration = parsed_data.get("duration_minutes")
    name = parsed_data.get("exercise_name") or parsed_data.get("log_type") or ""
    derived = _derived_duration_from_steps(
        duration, parsed_data.get("value"), parsed_data.get("unit")
    )
    duration_source = None
    if derived is not None:
        duration = derived
        duration_source = "steps_derived"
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

    met_source = "table" if row.source == "seed" else "ai_cached"
    out["calories_burned"] = round(row.met * weight_kg * (duration / 60.0), 1)
    out["met_value"] = row.met
    out["calorie_source"] = duration_source or met_source
    return out
