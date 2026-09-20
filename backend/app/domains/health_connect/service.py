from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.health.models import MenstrualCycle
from app.domains.health_connect.models import HealthConnectDailyActivity, HealthConnectSync
from app.domains.health_connect.schemas import HealthConnectSyncRequest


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
