import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.fitness.models import PhysicalFitnessLog

logger = logging.getLogger(__name__)

RECOMPUTE_TRIGGERS = {"duration_minutes", "exercise_name", "log_type"}


async def list_fitness_logs(db: AsyncSession, user_id: str) -> list[PhysicalFitnessLog]:
    result = await db.execute(
        select(PhysicalFitnessLog).where(PhysicalFitnessLog.user_id == user_id)
    )
    logs = list(result.scalars().all())
    logger.debug("Listed fitness logs user=%s count=%d", user_id, len(logs))
    return logs


async def get_fitness_log(db: AsyncSession, user_id: str, log_id: str) -> PhysicalFitnessLog | None:
    result = await db.execute(
        select(PhysicalFitnessLog).where(
            PhysicalFitnessLog.id == log_id, PhysicalFitnessLog.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


async def create_fitness_log(db: AsyncSession, user_id: str, data: dict) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    fitness_log = PhysicalFitnessLog(user_id=user_id, **data)
    cals, meta = await estimate_calories(db, user_id, fitness_log)
    fitness_log.calories_burned = cals
    fitness_log.met_value = meta.get("met")
    fitness_log.calorie_source = meta.get("source")
    db.add(fitness_log)
    await db.flush()
    logger.info(
        "Fitness log created id=%s user=%s calories=%s source=%s",
        fitness_log.id,
        user_id,
        cals,
        meta.get("source"),
    )
    await db.refresh(fitness_log)
    return fitness_log


async def update_fitness_log(
    db: AsyncSession, fitness_log: PhysicalFitnessLog, data: dict
) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    user_set_calories = "calories_burned" in data
    should_recompute = bool(RECOMPUTE_TRIGGERS & data.keys()) and not user_set_calories
    for key, value in data.items():
        setattr(fitness_log, key, value)
    if user_set_calories:
        # User-authored override wins; mark the source so future recomputes
        # don't silently clobber it.
        fitness_log.calorie_source = "user"
    elif should_recompute:
        cals, meta = await estimate_calories(db, fitness_log.user_id, fitness_log)
        fitness_log.calories_burned = cals
        fitness_log.met_value = meta.get("met")
        fitness_log.calorie_source = meta.get("source")
    await db.flush()
    await db.refresh(fitness_log)
    logger.info(
        "Fitness log updated id=%s user=%s recomputed=%s",
        fitness_log.id,
        fitness_log.user_id,
        should_recompute,
    )
    return fitness_log


async def delete_fitness_log(db: AsyncSession, fitness_log: PhysicalFitnessLog) -> None:
    logger.info("Fitness log deleted id=%s user=%s", fitness_log.id, fitness_log.user_id)
    await db.delete(fitness_log)
    await db.flush()
