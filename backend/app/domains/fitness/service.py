import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.owner_scoped import OwnerScopedResource
from app.domains.fitness.models import PhysicalFitnessLog

logger = logging.getLogger(__name__)

_fitness_logs = OwnerScopedResource(PhysicalFitnessLog, label="Fitness log")

USER_CALORIE_SOURCES = {"user", "user_declared"}
RECOMPUTE_TRIGGERS = {"duration_minutes", "exercise_name", "log_type"}


async def list_fitness_logs(db: AsyncSession, user_id: str) -> list[PhysicalFitnessLog]:
    return await _fitness_logs.list(db, user_id)


async def get_fitness_log(db: AsyncSession, user_id: str, log_id: str) -> PhysicalFitnessLog | None:
    return await _fitness_logs.get(db, user_id, log_id)


async def create_fitness_log(db: AsyncSession, user_id: str, data: dict) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    fitness_log = _fitness_logs.build(user_id, data)
    cals, meta = await estimate_calories(db, user_id, fitness_log)
    fitness_log.calories_burned = cals
    fitness_log.met_value = meta.get("met")
    fitness_log.calorie_source = meta.get("source")
    await _fitness_logs.persist(db, fitness_log)
    logger.info(
        "Fitness log calories id=%s user=%s calories=%s source=%s",
        fitness_log.id,
        user_id,
        cals,
        meta.get("source"),
    )
    write_effect(EffectResource.fitness)
    return fitness_log


async def update_fitness_log(
    db: AsyncSession, fitness_log: PhysicalFitnessLog, data: dict
) -> PhysicalFitnessLog:
    from app.domains.fitness.calories import estimate_calories

    user_set_calories = "calories_burned" in data
    # Calories the owner typed (now or earlier) are never overwritten by an estimate.
    owner_owned = fitness_log.calorie_source in USER_CALORIE_SOURCES
    should_recompute = (
        bool(RECOMPUTE_TRIGGERS & data.keys()) and not user_set_calories and not owner_owned
    )
    _fitness_logs.apply(fitness_log, data)
    if user_set_calories:
        # User-authored override wins; mark the source so future recomputes
        # don't silently clobber it.
        fitness_log.calorie_source = "user"
    elif should_recompute:
        cals, meta = await estimate_calories(db, fitness_log.user_id, fitness_log)
        fitness_log.calories_burned = cals
        fitness_log.met_value = meta.get("met")
        fitness_log.calorie_source = meta.get("source")
    await _fitness_logs.save_changes(db, fitness_log)
    logger.info(
        "Fitness log recomputed id=%s user=%s recomputed=%s",
        fitness_log.id,
        fitness_log.user_id,
        should_recompute,
    )
    write_effect(EffectResource.fitness)
    return fitness_log


async def delete_fitness_log(db: AsyncSession, fitness_log: PhysicalFitnessLog) -> None:
    await _fitness_logs.delete(db, fitness_log)
    write_effect(EffectResource.fitness)
