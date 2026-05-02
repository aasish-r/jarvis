import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.sleep.models import SleepLog

logger = logging.getLogger(__name__)


async def list_sleep_logs(db: AsyncSession, user_id: str) -> list[SleepLog]:
    result = await db.execute(select(SleepLog).where(SleepLog.user_id == user_id))
    logs = list(result.scalars().all())
    logger.debug("Listed sleep logs user=%s count=%d", user_id, len(logs))
    return logs


async def get_sleep_log(db: AsyncSession, user_id: str, log_id: str) -> SleepLog | None:
    result = await db.execute(
        select(SleepLog).where(SleepLog.id == log_id, SleepLog.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_sleep_log(db: AsyncSession, user_id: str, data: dict) -> SleepLog:
    sleep_log = SleepLog(user_id=user_id, **data)
    db.add(sleep_log)
    await db.flush()
    logger.info("Sleep log created id=%s user=%s", sleep_log.id, user_id)
    return sleep_log


async def update_sleep_log(db: AsyncSession, sleep_log: SleepLog, data: dict) -> SleepLog:
    for key, value in data.items():
        setattr(sleep_log, key, value)
    await db.flush()
    await db.refresh(sleep_log)
    logger.info("Sleep log updated id=%s user=%s", sleep_log.id, sleep_log.user_id)
    return sleep_log


async def delete_sleep_log(db: AsyncSession, sleep_log: SleepLog) -> None:
    logger.info("Sleep log deleted id=%s user=%s", sleep_log.id, sleep_log.user_id)
    await db.delete(sleep_log)
    await db.flush()
