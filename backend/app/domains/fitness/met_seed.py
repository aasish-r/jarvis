"""Seed MET values for common exercises.

Source: 2011 Compendium of Physical Activities (approximate values).
Keys are normalized: lower(), strip(). New entries should follow the
same convention.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.met_models import ExerciseMetValue

SEED_MET_VALUES: dict[str, float] = {
    "running": 9.8,
    "walking": 3.5,
    "brisk walking": 4.3,
    "cycling": 6.8,
    "weightlifting": 3.5,
    "strength training": 5.0,
    "yoga": 2.5,
    "swimming": 6.0,
    "hiking": 6.0,
    "rowing": 7.0,
    "elliptical": 5.0,
    "jump rope": 11.0,
    "pushups": 3.8,
    "pullups": 8.0,
    "sit-ups": 4.5,
    "squats": 5.0,
    "burpees": 8.0,
    "treadmill": 6.0,
    "stationary bike": 6.8,
    "stairmaster": 9.0,
    "pilates": 3.0,
    "crossfit": 8.0,
    "hiit": 8.0,
    "basketball": 6.5,
    "soccer": 7.0,
    "tennis": 7.3,
    "badminton": 5.5,
    "dancing": 4.8,
    "boxing": 7.8,
    "stretching": 2.3,
}


async def seed_met_values(db: AsyncSession) -> None:
    """Insert seed rows. Idempotent — skips keys that already exist."""
    from sqlalchemy import select

    existing = (await db.execute(select(ExerciseMetValue.exercise_key))).scalars().all()
    existing_keys = set(existing)
    for key, met in SEED_MET_VALUES.items():
        if key in existing_keys:
            continue
        db.add(ExerciseMetValue(exercise_key=key, met=met, source="seed"))
    await db.flush()
