import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.models import MentalFitnessLog

logger = logging.getLogger(__name__)


async def list_mental_logs(db: AsyncSession, user_id: str) -> list[MentalFitnessLog]:
    result = await db.execute(select(MentalFitnessLog).where(MentalFitnessLog.user_id == user_id))
    logs = list(result.scalars().all())
    logger.debug("Listed mental logs user=%s count=%d", user_id, len(logs))
    return logs


async def get_mental_log(db: AsyncSession, user_id: str, log_id: str) -> MentalFitnessLog | None:
    result = await db.execute(
        select(MentalFitnessLog).where(
            MentalFitnessLog.id == log_id, MentalFitnessLog.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


async def create_mental_log(db: AsyncSession, user_id: str, data: dict) -> MentalFitnessLog:
    mental_log = MentalFitnessLog(user_id=user_id, **data)
    db.add(mental_log)
    await db.flush()
    logger.info("Mental log created id=%s user=%s", mental_log.id, user_id)
    return mental_log


async def update_mental_log(
    db: AsyncSession, mental_log: MentalFitnessLog, data: dict
) -> MentalFitnessLog:
    for key, value in data.items():
        setattr(mental_log, key, value)
    await db.flush()
    await db.refresh(mental_log)
    logger.info("Mental log updated id=%s user=%s", mental_log.id, mental_log.user_id)
    return mental_log


async def delete_mental_log(db: AsyncSession, mental_log: MentalFitnessLog) -> None:
    logger.info("Mental log deleted id=%s user=%s", mental_log.id, mental_log.user_id)
    await db.delete(mental_log)
    await db.flush()
