"""Planner domain service — slot CRUD with task-date mirroring (D-10 through D-16)."""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.tasks.models import Task
from app.domains.tasks.service import schedule_task

logger = logging.getLogger(__name__)

# Fields allowed for update via PATCH (D-15 allowlist).
_UPDATABLE_FIELDS = frozenset({"starts_at", "ends_at", "block_type", "effort_category", "notes"})


async def get_slot(db: AsyncSession, user_id: str, slot_id: str) -> TimeBlock | None:
    """Fetch a single slot by id + user_id."""
    result = await db.execute(
        select(TimeBlock).where(TimeBlock.id == slot_id, TimeBlock.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def list_slots_for_day(
    db: AsyncSession, user_id: str, start_utc: datetime, end_utc: datetime
) -> list[TimeBlock]:
    """Return planned slots whose starts_at falls within [start_utc, end_utc)."""
    result = await db.execute(
        select(TimeBlock)
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
            TimeBlock.status == "planned",
        )
        .order_by(TimeBlock.starts_at)
    )
    return list(result.scalars().all())


async def create_slot(db: AsyncSession, user_id: str, data: dict) -> TimeBlock:
    """Create a new time slot and mirror scheduled_date to linked tasks (D-14)."""
    task_ids: list[str] = data.pop("task_ids", [])
    block = TimeBlock(id=str(uuid.uuid4()), user_id=user_id, **data)
    db.add(block)
    await db.flush()

    if task_ids:
        # Validate task ownership and insert junction rows.
        result = await db.execute(
            select(Task).where(Task.id.in_(task_ids), Task.user_id == user_id)
        )
        tasks = list(result.scalars().all())
        for task in tasks:
            await db.execute(
                time_block_tasks.insert().values(time_block_id=block.id, task_id=task.id)
            )
            # Date mirror: task belongs to the slot's day (D-14).
            await schedule_task(
                db, task, scheduled_date=block.starts_at.date(), scheduled_time=None
            )

    await db.refresh(block)
    logger.info("Slot created id=%s user=%s task_count=%d", block.id, user_id, len(task_ids))
    return block


async def update_slot(db: AsyncSession, user_id: str, block: TimeBlock, data: dict) -> TimeBlock:
    """Update a slot's fields and/or task links (D-15)."""
    task_ids: list[str] | None = data.pop("task_ids", None)

    # Apply scalar field changes (allowlist).
    starts_at_changed = False
    for key, value in data.items():
        if key in _UPDATABLE_FIELDS:
            if key == "starts_at" and value != block.starts_at:
                starts_at_changed = True
            setattr(block, key, value)

    if task_ids is not None:
        # Replace junction: delete old, insert new.
        await db.execute(
            time_block_tasks.delete().where(time_block_tasks.c.time_block_id == block.id)
        )
        result = await db.execute(
            select(Task).where(Task.id.in_(task_ids), Task.user_id == user_id)
        )
        tasks = list(result.scalars().all())
        for task in tasks:
            await db.execute(
                time_block_tasks.insert().values(time_block_id=block.id, task_id=task.id)
            )
            await schedule_task(
                db, task, scheduled_date=block.starts_at.date(), scheduled_time=None
            )
    elif starts_at_changed:
        # starts_at day changed but task list unchanged — mirror new date to existing tasks.
        for task in block.tasks:
            await schedule_task(
                db, task, scheduled_date=block.starts_at.date(), scheduled_time=None
            )

    await db.flush()
    await db.refresh(block)
    logger.info("Slot updated id=%s user=%s", block.id, user_id)
    return block


async def cancel_slot(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Soft-cancel a slot (D-11/D-16). Does NOT clear linked tasks' scheduled_date."""
    block.status = "cancelled"
    await db.flush()
    await db.refresh(block)
    logger.info("Slot cancelled id=%s user=%s", block.id, user_id)
    return block
