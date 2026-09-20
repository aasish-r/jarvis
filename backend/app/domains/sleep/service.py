from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource
from app.core.owner_scoped import OwnerScopedResource
from app.core.time import today as user_today
from app.domains.sleep.models import SleepLog

sleep_logs = OwnerScopedResource(SleepLog, label="Sleep log", effect=EffectResource.sleep)


async def list_recent_sleep_logs(db: AsyncSession, user_id: str, days: int) -> list[SleepLog]:
    return await sleep_logs.recent(db, user_id, days, today=await user_today(db, user_id))


async def get_sleep_log(db: AsyncSession, user_id: str, log_id: str) -> SleepLog | None:
    return await sleep_logs.get(db, user_id, log_id)


async def create_sleep_log(db: AsyncSession, user_id: str, data: dict) -> SleepLog:
    return await sleep_logs.create(db, user_id, data)


async def delete_sleep_log(db: AsyncSession, sleep_log: SleepLog) -> None:
    await sleep_logs.delete(db, sleep_log)
