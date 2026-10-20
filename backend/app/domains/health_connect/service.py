from datetime import UTC, date, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import today
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.health.access import resolve_period_profile
from app.domains.health.models import MenstrualCycle
from app.domains.health_connect.models import HealthConnectDailyActivity, HealthConnectSync
from app.domains.health_connect.schemas import HealthConnectSyncRequest
from app.domains.sleep.service import record_sleep_evidence


async def sync_health_connect(
    db: AsyncSession, user_id: str, data: HealthConnectSyncRequest
) -> None:
    """Validate ownership first, then upsert a complete device batch."""
    sync = await db.get(HealthConnectSync, user_id)
    if sync and sync.disconnected_at is not None:
        raise ValueError("Health Connect is disconnected")
    period_ids = [row.source_id for row in data.periods]
    workout_ids = [row.source_id for row in data.workouts]
    if period_ids:
        rows = (
            await db.execute(
                select(MenstrualCycle).where(MenstrualCycle.source_record_id.in_(period_ids))
            )
        ).scalars()
        if any(row.user_id != user_id for row in rows):
            raise ValueError("period source_id belongs to another user")
    if workout_ids:
        rows = (
            await db.execute(
                select(PhysicalFitnessLog).where(
                    PhysicalFitnessLog.source_record_id.in_(workout_ids)
                )
            )
        ).scalars()
        if any(row.user_id != user_id for row in rows):
            raise ValueError("workout source_id belongs to another user")

    for row in data.periods:
        record = await db.scalar(
            select(MenstrualCycle).where(MenstrualCycle.source_record_id == row.source_id)
        )
        if record is None:
            db.add(
                MenstrualCycle(
                    user_id=user_id,
                    source_kind="health_connect",
                    source_record_id=row.source_id,
                    start_date=row.start_date,
                    end_date=row.end_date,
                    source_label=row.source_label,
                )
            )
        else:
            record.start_date, record.end_date, record.source_label = (
                row.start_date,
                row.end_date,
                row.source_label,
            )
    for row in data.workouts:
        record = await db.scalar(
            select(PhysicalFitnessLog).where(PhysicalFitnessLog.source_record_id == row.source_id)
        )
        duration = int((row.end_time - row.start_time).total_seconds() // 60)
        values = {
            "date": row.date,
            "log_type": "workout",
            "exercise_name": row.workout_type,
            "duration_minutes": duration,
            "calories_burned": row.calories_burned,
            "calorie_source": "health_connect",
            "status": "confirmed",
            "source_kind": "health_connect",
            "source_record_id": row.source_id,
            "source_label": row.source_label,
            "imported_at": datetime.now(),
            # DB timestamps are timezone-less; normalize all Health Connect instants to UTC.
            "started_at": row.start_time.astimezone(UTC).replace(tzinfo=None),
        }
        if record is None:
            db.add(PhysicalFitnessLog(user_id=user_id, **values))
        else:
            for key, value in values.items():
                setattr(record, key, value)
    for row in data.daily_activity:
        record = await db.scalar(
            select(HealthConnectDailyActivity).where(
                HealthConnectDailyActivity.user_id == user_id,
                HealthConnectDailyActivity.date == row.date,
            )
        )
        if record is None:
            db.add(
                HealthConnectDailyActivity(
                    user_id=user_id,
                    date=row.date,
                    steps=row.steps,
                    active_calories_burned=row.active_calories_burned,
                    source_label=row.source_label,
                )
            )
        else:
            record.steps, record.source_label = row.steps, row.source_label
            if row.active_calories_burned is not None:
                record.active_calories_burned = row.active_calories_burned
    # Additive sleep evidence (#194): the device uploads its retained snapshot;
    # a category the request omits is left exactly as it was. The sleep domain
    # owns the rows and emits the `sleep` effect.
    if (
        data.sleep_sessions is not None
        or data.activity_windows is not None
        or data.sleep_windows is not None
    ):
        await record_sleep_evidence(
            db,
            user_id,
            sessions=data.sleep_sessions,
            activity_windows=data.activity_windows,
            device_windows=data.sleep_windows,
        )
    if sync is None:
        sync = HealthConnectSync(user_id=user_id)
        db.add(sync)
    sync.connected_at = sync.connected_at or datetime.now()
    sync.last_synced_at = datetime.now()
    sync.cursor = data.cursor
    await db.flush()
    write_effect(EffectResource.health)
    if data.workouts:
        write_effect(EffectResource.fitness)


async def disconnect_health_connect(db: AsyncSession, user_id: str) -> None:
    """Stamp the user's sync row disconnected so later syncs are refused."""
    sync = await db.get(HealthConnectSync, user_id)
    if sync is None:
        sync = HealthConnectSync(user_id=user_id)
        db.add(sync)
    sync.disconnected_at = datetime.now()
    await db.flush()
    write_effect(EffectResource.health)


async def get_sync_status(db: AsyncSession, user_id: str) -> dict:
    """Connection state for the status route."""
    sync = await db.get(HealthConnectSync, user_id)
    return {
        "connected": bool(sync and sync.disconnected_at is None),
        "last_synced_at": sync.last_synced_at if sync else None,
        "categories": ["periods", "steps", "workouts"],
    }


async def period_rail(
    db: AsyncSession,
    user_id: str,
    profile_user_id: str | None,
    date_from: date,
    date_to: date,
) -> dict:
    """Cycle history plus the next-start estimate for the cycle rail.

    Raises ``LookupError`` when the period profile is not visible to the actor.
    """
    owner = await resolve_period_profile(db, user_id, profile_user_id, "view")
    history = (
        (
            await db.execute(
                select(MenstrualCycle)
                .where(MenstrualCycle.user_id == owner.id)
                .order_by(MenstrualCycle.start_date)
            )
        )
        .scalars()
        .all()
    )
    cycles = (
        (
            await db.execute(
                select(MenstrualCycle)
                .where(MenstrualCycle.user_id == owner.id, MenstrualCycle.start_date <= date_to)
                .where(MenstrualCycle.end_date.is_(None) | (MenstrualCycle.end_date >= date_from))
                .order_by(MenstrualCycle.start_date)
            )
        )
        .scalars()
        .all()
    )
    recorded = [{"start_date": row.start_date, "end_date": row.end_date} for row in cycles]
    starts = [row.start_date for row in history]
    estimate = None
    if len(starts) >= 2:
        recent_starts = starts[-7:]
        interval = round(
            median(
                (later - earlier).days
                for earlier, later in zip(recent_starts[:-1], recent_starts[1:], strict=True)
            )
        )
        durations = [
            (row.end_date - row.start_date).days + 1 for row in history[-7:] if row.end_date
        ]
        expected = starts[-1] + timedelta(days=interval)
        estimate = {
            "start_date": expected,
            "end_date": expected + timedelta(days=round(median(durations)) - 1)
            if durations
            else None,
            "late_days": max(0, (await today(db, owner.id) - expected).days),
        }
    return {"recorded": recorded, "estimate": estimate}
