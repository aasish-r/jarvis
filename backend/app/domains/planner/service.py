"""Planner domain service — slot CRUD with task-date mirroring (D-10 through D-16)."""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.tasks.models import Task
from app.domains.tasks.service import schedule_task

logger = logging.getLogger(__name__)

_UNSET = object()

# Fields allowed for update via PATCH (D-15 allowlist).
_UPDATABLE_FIELDS = frozenset(
    {"title", "starts_at", "ends_at", "block_type", "effort_category", "notes"}
)

_DEFAULT_TITLES = {
    "task": "Task Block",
    "focus": "Focus Block",
    "break": "Break",
    "personal": "Personal Block",
}


def _normalize_title(title: str | None) -> str | None:
    if title is None:
        return None
    stripped = title.strip()
    return stripped[:255] or None


def _title_from_effort_category(category: str) -> str:
    return f"{category.replace('_', ' ').title()} Block"


def _title_from_tasks(tasks: list[Task]) -> str | None:
    titles = [task.title.strip() for task in tasks if task.title.strip()]
    if not titles:
        return None
    if len(titles) == 1:
        return titles[0][:255]
    return f"{titles[0]} + {len(titles) - 1} more"[:255]


async def _resolve_goal_id(
    db: AsyncSession,
    user_id: str,
    *,
    explicit_goal_id: str | None,
    tasks: list[Task],
) -> str | None:
    """Determine the final goal_id for a slot.

    Priority: explicit goal_id > all tasks sharing one goal > None.
    Validates that the goal exists and belongs to the user.
    """
    if explicit_goal_id is not None:
        result = await db.execute(
            select(Goal).where(Goal.id == explicit_goal_id, Goal.user_id == user_id)
        )
        goal = result.scalar_one_or_none()
        if goal is None:
            raise ValueError(f"Goal {explicit_goal_id} not found")
        return explicit_goal_id

    if not tasks:
        return None

    task_goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(task_goal_ids) == 1:
        return next(iter(task_goal_ids))

    return None


async def _resolve_slot_life_area(
    db: AsyncSession,
    user_id: str,
    *,
    explicit_life_area: str | None,
    tasks: list[Task],
    goal_id: str | None = None,
) -> str:
    if explicit_life_area is not None:
        return explicit_life_area

    if not tasks:
        # Direct goal fallback (no tasks)
        if goal_id:
            result = await db.execute(
                select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
            )
            goal = result.scalar_one_or_none()
            if goal is not None:
                return goal.life_area
        return "personal"

    task_areas = {task.life_area for task in tasks if task.life_area}
    if len(task_areas) == 1:
        return next(iter(task_areas))
    if len(task_areas) > 1:
        raise ValueError("life_area is required when linked tasks span work and personal")

    goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(goal_ids) == 1:
        gid = next(iter(goal_ids))
        result = await db.execute(select(Goal).where(Goal.id == gid, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal is not None:
            return goal.life_area

    # Direct goal fallback
    if goal_id:
        result = await db.execute(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal is not None:
            return goal.life_area

    return "personal"


async def _derive_slot_title(
    db: AsyncSession,
    user_id: str,
    *,
    title: str | None,
    block_type: str,
    effort_category: str | None,
    tasks: list[Task],
    goal_id: str | None = None,
) -> str:
    explicit_title = _normalize_title(title)
    if explicit_title:
        return explicit_title

    # Direct goal link (highest priority after explicit title)
    if goal_id:
        result = await db.execute(select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal and goal.name.strip():
            return goal.name.strip()[:255]

    # Task-shared goal (existing logic)
    task_goal_ids = {task.goal_id for task in tasks if task.goal_id}
    if len(task_goal_ids) == 1:
        tid = next(iter(task_goal_ids))
        result = await db.execute(select(Goal).where(Goal.id == tid, Goal.user_id == user_id))
        goal = result.scalar_one_or_none()
        if goal and goal.name.strip():
            return goal.name.strip()[:255]

    task_categories = {task.effort_category for task in tasks if task.effort_category}
    if len(task_categories) == 1:
        return _title_from_effort_category(next(iter(task_categories)))
    if effort_category:
        return _title_from_effort_category(effort_category)

    task_title = _title_from_tasks(tasks)
    if task_title:
        return task_title

    return _DEFAULT_TITLES.get(block_type, "Time Block")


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
    requested_title = data.pop("title", None)
    requested_life_area = data.pop("life_area", None)
    requested_goal_id: str | None = data.pop("goal_id", None)
    tasks: list[Task] = []
    if task_ids:
        result = await db.execute(
            select(Task).where(Task.id.in_(task_ids), Task.user_id == user_id)
        )
        tasks = list(result.scalars().all())

    goal_id = await _resolve_goal_id(db, user_id, explicit_goal_id=requested_goal_id, tasks=tasks)
    data["goal_id"] = goal_id

    data["title"] = await _derive_slot_title(
        db,
        user_id,
        title=requested_title,
        block_type=data["block_type"],
        effort_category=data.get("effort_category"),
        tasks=tasks,
        goal_id=goal_id,
    )
    data["life_area"] = await _resolve_slot_life_area(
        db, user_id, explicit_life_area=requested_life_area, tasks=tasks, goal_id=goal_id
    )
    block = TimeBlock(id=str(uuid.uuid4()), user_id=user_id, **data)
    db.add(block)
    await db.flush()

    if tasks:
        # Validate task ownership and insert junction rows.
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
    requested_life_area = data.pop("life_area", None) if "life_area" in data else None

    requested_goal_id: str | None | object = _UNSET
    if "goal_id" in data:
        requested_goal_id = data.pop("goal_id")
    title_explicitly_set = "title" in data

    # Apply scalar field changes (allowlist).
    starts_at_changed = False
    for key, value in data.items():
        if key in _UPDATABLE_FIELDS:
            if key == "title":
                value = _normalize_title(value) or block.title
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

        # Resolve goal_id changes
        if requested_goal_id is not _UNSET:
            goal_id = await _resolve_goal_id(
                db, user_id, explicit_goal_id=requested_goal_id, tasks=tasks
            )
            block.goal_id = goal_id
        else:
            # task_ids changed but goal_id not explicitly set — re-derive
            goal_id = await _resolve_goal_id(db, user_id, explicit_goal_id=None, tasks=tasks)
            block.goal_id = goal_id

        block.life_area = await _resolve_slot_life_area(
            db, user_id, explicit_life_area=requested_life_area, tasks=tasks, goal_id=block.goal_id
        )
    elif starts_at_changed:
        # starts_at day changed but task list unchanged — mirror new date to existing tasks.
        for task in block.tasks:
            await schedule_task(
                db, task, scheduled_date=block.starts_at.date(), scheduled_time=None
            )
        if requested_goal_id is not _UNSET:
            goal_id = await _resolve_goal_id(
                db, user_id, explicit_goal_id=requested_goal_id, tasks=block.tasks
            )
            block.goal_id = goal_id
        if requested_life_area is not None:
            block.life_area = requested_life_area
        else:
            block.life_area = await _resolve_slot_life_area(
                db, user_id, explicit_life_area=None, tasks=block.tasks, goal_id=block.goal_id
            )
    else:
        # No task_ids change, no starts_at change
        if requested_goal_id is not _UNSET:
            goal_id = await _resolve_goal_id(
                db, user_id, explicit_goal_id=requested_goal_id, tasks=block.tasks
            )
            block.goal_id = goal_id
        if requested_life_area is not None:
            block.life_area = requested_life_area

    # Re-derive title if goal_id or task_ids changed (unless title was explicitly set)
    if (requested_goal_id is not _UNSET or task_ids is not None) and not title_explicitly_set:
        block.title = await _derive_slot_title(
            db,
            user_id,
            title=None,
            block_type=block.block_type,
            effort_category=block.effort_category,
            tasks=block.tasks,
            goal_id=block.goal_id,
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
