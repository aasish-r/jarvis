from collections.abc import Collection
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.models import MenstrualBleedDay
from app.domains.health.schemas import BleedDayUpsert, PeriodOverlap


async def list_bleed_days(
    db: AsyncSession, user_id: str, date_from: date, date_to: date
) -> list[MenstrualBleedDay]:
    result = await db.execute(
        select(MenstrualBleedDay)
        .where(
            MenstrualBleedDay.user_id == user_id,
            MenstrualBleedDay.date >= date_from,
            MenstrualBleedDay.date <= date_to,
        )
        .order_by(MenstrualBleedDay.date)
    )
    return list(result.scalars())


async def upsert_bleed_day(
    db: AsyncSession, user_id: str, data: BleedDayUpsert
) -> MenstrualBleedDay:
    result = await db.execute(
        select(MenstrualBleedDay).where(
            MenstrualBleedDay.user_id == user_id, MenstrualBleedDay.date == data.date
        )
    )
    bleed_day = result.scalar_one_or_none()
    if bleed_day is None:
        bleed_day = MenstrualBleedDay(user_id=user_id, **data.model_dump())
        db.add(bleed_day)
    else:
        bleed_day.flow = data.flow
        bleed_day.note = data.note
    await db.flush()
    await db.refresh(bleed_day)
    return bleed_day


async def delete_bleed_day(db: AsyncSession, user_id: str, bleed_date: date) -> bool:
    result = await db.execute(
        select(MenstrualBleedDay).where(
            MenstrualBleedDay.user_id == user_id, MenstrualBleedDay.date == bleed_date
        )
    )
    bleed_day = result.scalar_one_or_none()
    if bleed_day is None:
        return False
    await db.delete(bleed_day)
    await db.flush()
    return True


async def period_overlap(db: AsyncSession, user_id: str, dates: Collection[date]) -> PeriodOverlap:
    if not dates:
        return PeriodOverlap(reported_days=0, overlap_days=0, overlap_dates=[])
    result = await db.execute(
        select(MenstrualBleedDay.date).where(
            MenstrualBleedDay.user_id == user_id, MenstrualBleedDay.date.in_(dates)
        )
    )
    overlap_dates = sorted(result.scalars())
    return PeriodOverlap(
        reported_days=len(dates), overlap_days=len(overlap_dates), overlap_dates=overlap_dates
    )
