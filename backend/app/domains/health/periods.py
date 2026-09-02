from collections.abc import Collection
from datetime import date, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import User
from app.domains.health.models import MenstrualBleedDay, MenstrualCycle
from app.domains.health.schemas import (
    BleedDayResponse,
    BleedDayUpsert,
    CycleContext,
    CycleRangeContext,
    HealthRecordAuthor,
    MenstrualCycleCreate,
    MenstrualCycleResponse,
    MenstrualCycleUpdate,
    PeriodOverlap,
)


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


async def get_bleed_day(
    db: AsyncSession, user_id: str, bleed_date: date
) -> MenstrualBleedDay | None:
    return await db.scalar(
        select(MenstrualBleedDay).where(
            MenstrualBleedDay.user_id == user_id, MenstrualBleedDay.date == bleed_date
        )
    )


async def bleed_day_response(db: AsyncSession, bleed_day: MenstrualBleedDay) -> BleedDayResponse:
    author = await db.get(User, bleed_day.recorded_by_user_id)
    return BleedDayResponse.model_validate(
        {**bleed_day.__dict__, "recorded_by": HealthRecordAuthor.model_validate(author)}
    )


async def upsert_bleed_day(
    db: AsyncSession,
    user_id: str,
    data: BleedDayUpsert,
    recorded_by_user_id: str | None = None,
) -> MenstrualBleedDay:
    bleed_day = await get_bleed_day(db, user_id, data.date)
    if bleed_day is None:
        bleed_day = MenstrualBleedDay(
            user_id=user_id,
            recorded_by_user_id=recorded_by_user_id or user_id,
            **data.model_dump(),
        )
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


async def list_cycles(
    db: AsyncSession, user_id: str, date_from: date, date_to: date
) -> list[MenstrualCycle]:
    rows = await db.execute(
        select(MenstrualCycle)
        .where(MenstrualCycle.user_id == user_id, MenstrualCycle.start_date <= date_to)
        .where((MenstrualCycle.end_date.is_(None)) | (MenstrualCycle.end_date >= date_from))
        .order_by(MenstrualCycle.start_date)
    )
    return list(rows.scalars())


async def start_cycle(
    db: AsyncSession,
    user_id: str,
    data: MenstrualCycleCreate,
    recorded_by_user_id: str | None = None,
) -> MenstrualCycle:
    cycle = await db.scalar(
        select(MenstrualCycle).where(
            MenstrualCycle.user_id == user_id, MenstrualCycle.start_date == data.start_date
        )
    )
    if cycle is None:
        cycle = MenstrualCycle(
            user_id=user_id,
            recorded_by_user_id=recorded_by_user_id or user_id,
            start_date=data.start_date,
        )
        db.add(cycle)
    await db.flush()
    await db.refresh(cycle)
    return cycle


async def get_cycle(db: AsyncSession, user_id: str, start_date: date) -> MenstrualCycle | None:
    return await db.scalar(
        select(MenstrualCycle).where(
            MenstrualCycle.user_id == user_id, MenstrualCycle.start_date == start_date
        )
    )


async def cycle_response(db: AsyncSession, cycle: MenstrualCycle) -> MenstrualCycleResponse:
    author = await db.get(User, cycle.recorded_by_user_id)
    return MenstrualCycleResponse.model_validate(
        {**cycle.__dict__, "recorded_by": HealthRecordAuthor.model_validate(author)}
    )


async def update_cycle(
    db: AsyncSession, user_id: str, start_date: date, data: MenstrualCycleUpdate
) -> MenstrualCycle:
    cycle = await db.scalar(
        select(MenstrualCycle).where(
            MenstrualCycle.user_id == user_id, MenstrualCycle.start_date == start_date
        )
    )
    if cycle is None:
        raise LookupError("Period not found")
    if data.end_date is not None:
        overlaps = await db.scalar(
            select(MenstrualCycle.id).where(
                MenstrualCycle.user_id == user_id,
                MenstrualCycle.id != cycle.id,
                MenstrualCycle.start_date <= data.end_date,
                MenstrualCycle.end_date.is_not(None),
                MenstrualCycle.end_date >= cycle.start_date,
            )
        )
        if overlaps:
            raise ValueError("Period dates overlap another recorded period")
    cycle.end_date = data.end_date
    await db.flush()
    await db.refresh(cycle)
    return cycle


async def delete_cycle(db: AsyncSession, user_id: str, start_date: date) -> bool:
    cycle = await db.scalar(
        select(MenstrualCycle).where(
            MenstrualCycle.user_id == user_id, MenstrualCycle.start_date == start_date
        )
    )
    if cycle is None:
        return False
    await db.delete(cycle)
    await db.flush()
    return True


async def cycle_context(db: AsyncSession, user_id: str, target: date) -> CycleContext:
    cycles = (
        (
            await db.execute(
                select(MenstrualCycle)
                .where(MenstrualCycle.user_id == user_id)
                .order_by(MenstrualCycle.start_date)
            )
        )
        .scalars()
        .all()
    )
    starts = [cycle.start_date for cycle in cycles]
    if len(starts) < 2:
        current = next((cycle for cycle in reversed(cycles) if cycle.start_date <= target), None)
        if current and (current.end_date is None or target <= current.end_date):
            return CycleContext(label="During your recorded period", confidence="building")
        if (
            current
            and current.end_date
            and target > current.end_date
            and target <= current.end_date + timedelta(days=7)
        ):
            return CycleContext(
                label=f"{(target - current.end_date).days} days after your recorded period ended",
                confidence="building",
            )
        return CycleContext(confidence="building")
    recent_starts = starts[-7:]
    interval = round(
        median(
            [
                (later - earlier).days
                for earlier, later in zip(recent_starts[:-1], recent_starts[1:], strict=True)
            ]
        )
    )
    current = next((cycle for cycle in reversed(cycles) if cycle.start_date <= target), None)
    estimated_next = starts[-1] + timedelta(days=interval)
    if current and (current.end_date is None or target <= current.end_date):
        return CycleContext(
            label="During your recorded period",
            confidence="estimated",
            estimated_next_start=estimated_next,
        )
    if (
        current
        and current.end_date
        and target > current.end_date
        and target <= current.end_date + timedelta(days=7)
    ):
        return CycleContext(
            label=f"{(target - current.end_date).days} days after your recorded period ended",
            confidence="estimated",
            estimated_next_start=estimated_next,
        )
    if target < estimated_next and estimated_next - target <= timedelta(days=7):
        return CycleContext(
            label=f"{(estimated_next - target).days} days before your estimated next period",
            confidence="estimated",
            estimated_next_start=estimated_next,
        )
    return CycleContext(confidence="estimated", estimated_next_start=estimated_next)


async def cycle_range_context(
    db: AsyncSession, user_id: str, date_from: date, date_to: date
) -> CycleRangeContext:
    context = await cycle_context(db, user_id, date_to)
    return CycleRangeContext(
        **context.model_dump(),
        cycles=[
            await cycle_response(db, cycle)
            for cycle in await list_cycles(db, user_id, date_from, date_to)
        ],
    )
