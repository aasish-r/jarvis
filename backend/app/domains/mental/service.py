from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.mental.models import MentalFitnessLog


async def list_mental_logs(db: AsyncSession, user_id: str) -> list[MentalFitnessLog]:
    result = await db.execute(select(MentalFitnessLog).where(MentalFitnessLog.user_id == user_id))
    return list(result.scalars().all())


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
    return mental_log


async def update_mental_log(
    db: AsyncSession, mental_log: MentalFitnessLog, data: dict
) -> MentalFitnessLog:
    for key, value in data.items():
        setattr(mental_log, key, value)
    await db.flush()
    await db.refresh(mental_log)
    return mental_log


async def delete_mental_log(db: AsyncSession, mental_log: MentalFitnessLog) -> None:
    await db.delete(mental_log)
    await db.flush()
