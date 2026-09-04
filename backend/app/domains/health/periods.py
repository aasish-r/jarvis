from collections.abc import Collection
from datetime import date, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.health.models import MenstrualCycle
from app.domains.health.schemas import CycleContext, PeriodOverlap


async def list_cycles(
    db: AsyncSession, user_id: str, date_from: date, date_to: date
) -> list[MenstrualCycle]:
    rows = await db.execute(
        select(MenstrualCycle)
        .where(MenstrualCycle.user_id == user_id, MenstrualCycle.start_date <= date_to)
        .where(MenstrualCycle.end_date.is_(None) | (MenstrualCycle.end_date >= date_from))
        .order_by(MenstrualCycle.start_date)
    )
    return list(rows.scalars())


async def period_overlap(db: AsyncSession, user_id: str, dates: Collection[date]) -> PeriodOverlap:
    cycles = await list_cycles(db, user_id, min(dates), max(dates)) if dates else []
    overlap_dates = sorted(
        day
        for day in dates
        if any(cycle.start_date <= day <= (cycle.end_date or day) for cycle in cycles)
    )
    return PeriodOverlap(
        reported_days=len(dates), overlap_days=len(overlap_dates), overlap_dates=overlap_dates
    )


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
        return CycleContext(confidence="building")
    interval = round(
        median(
            (later - earlier).days
            for earlier, later in zip(starts[-7:-1], starts[-6:], strict=True)
        )
    )
    return CycleContext(
        confidence="estimated", estimated_next_start=starts[-1] + timedelta(days=interval)
    )
