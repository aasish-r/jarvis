import logging
from datetime import date as date_type
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.fitness.weight_models import WeightLog

logger = logging.getLogger(__name__)

MIN_WEIGHT_KG = 20.0
MAX_WEIGHT_KG = 300.0


def validate_weight(weight_kg: float) -> str | None:
    if weight_kg < MIN_WEIGHT_KG or weight_kg > MAX_WEIGHT_KG:
        return "Weight looks off — mind checking?"
    return None


async def upsert_weight(
    db: AsyncSession,
    user_id: str,
    weight_kg: float,
    date: date_type,
    notes: str | None = None,
    source_id: str | None = None,
    replace_source: bool = False,
) -> WeightLog:
    stmt = select(WeightLog).where(
        WeightLog.user_id == user_id,
        WeightLog.date == date,
        WeightLog.status == "confirmed",
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        existing.weight_kg = weight_kg
        if notes is not None:
            existing.notes = notes
        if source_id is not None or replace_source:
            existing.source_id = source_id
        await db.flush()
        await db.refresh(existing)
        logger.info("WeightLog updated user=%s date=%s", user_id, date)
        write_effect(EffectResource.fitness)
        return existing

    log = WeightLog(
        user_id=user_id,
        weight_kg=weight_kg,
        date=date,
        notes=notes,
        source_id=source_id,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    await db.refresh(log)
    logger.info("WeightLog created user=%s date=%s", user_id, date)
    write_effect(EffectResource.fitness)
    return log


async def get_confirmed_weight_for_date(
    db: AsyncSession, user_id: str, day: date_type
) -> WeightLog | None:
    """The user's confirmed weigh-in for a specific day, if one exists."""
    stmt = select(WeightLog).where(
        WeightLog.user_id == user_id,
        WeightLog.date == day,
        WeightLog.status == "confirmed",
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_weight_log(db: AsyncSession, user_id: str, log_id: str) -> WeightLog | None:
    stmt = select(WeightLog).where(WeightLog.id == log_id, WeightLog.user_id == user_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def delete_weight_log(db: AsyncSession, log: WeightLog) -> None:
    await db.delete(log)
    await db.flush()
    write_effect(EffectResource.fitness)


async def list_weights_in_range(
    db: AsyncSession, user_id: str, start: date_type, end: date_type
) -> list[WeightLog]:
    stmt = (
        select(WeightLog)
        .where(
            WeightLog.user_id == user_id,
            WeightLog.status == "confirmed",
            WeightLog.date >= start,
            WeightLog.date <= end,
        )
        .order_by(WeightLog.date.asc())
    )
    return list((await db.execute(stmt)).scalars().all())


def compute_ma7(rows: list[WeightLog]) -> dict[date_type, float | None]:
    """Return {date -> MA7 value or None if <7 rows yet}."""
    by_date = {r.date: r.weight_kg for r in rows}
    sorted_dates = sorted(by_date)
    out: dict[date_type, float | None] = {}
    for i, d in enumerate(sorted_dates):
        if i < 6:
            out[d] = None
            continue
        window = [by_date[sorted_dates[j]] for j in range(i - 6, i + 1)]
        out[d] = sum(window) / 7
    return out


def downsample_weekly(rows: list[WeightLog]) -> list[tuple[date_type, float]]:
    """Group by ISO week, return (week_start_monday, avg_kg) sorted ascending."""
    buckets: dict[date_type, list[float]] = {}
    for r in rows:
        monday = r.date - timedelta(days=r.date.weekday())
        buckets.setdefault(monday, []).append(r.weight_kg)
    return sorted([(d, sum(v) / len(v)) for d, v in buckets.items()])


async def get_current_weight_kg(db: AsyncSession, user_id: str) -> float | None:
    """Most recent confirmed WeightLog.weight_kg for the user, or None."""
    stmt = (
        select(WeightLog)
        .where(WeightLog.user_id == user_id, WeightLog.status == "confirmed")
        .order_by(WeightLog.date.desc(), WeightLog.created_at.desc())
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    return row.weight_kg if row else None
