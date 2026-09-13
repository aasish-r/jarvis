"""Planner domain service — slot CRUD with task-date mirroring (D-10 through D-16)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.feedback_learning_extractor import FeedbackLearningExtractor, derive_polarity
from app.core.time import _user_tz, day_bounds
from app.domains.goals.models import Goal
from app.domains.learnings.service import create_evidence, create_learning
from app.domains.notifications.service import cancel_by_ref, schedule
from app.domains.planner.models import SessionFeedback, TimeBlock, time_block_tasks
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
_FEEDBACK_BLOCK_TYPES = ("focus", "task")
_FEEDBACK_STATUSES = ("done", "missed")
AUTO_MISS_GRACE_MINUTES = 90
_AUTO_MISSABLE_TYPES = ("focus", "task")
_SLOT_NOTIFICATION_KINDS = ("slot_lead", "slot_start", "focus_checkin")


@dataclass(frozen=True)
class SnoozeResult:
    block: TimeBlock
    recommend_replan: bool


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def sync_slot_notifications(
    db: AsyncSession, block: TimeBlock, *, now: datetime | None = None
) -> None:
    """Make pending reminders exactly match the current canonical slot state."""
    now = now or datetime.now(UTC)
    if block.status != "planned":
        for kind in _SLOT_NOTIFICATION_KINDS:
            await cancel_by_ref(db, block.user_id, kind, block.id)
        return

    reminders = (
        ("slot_lead", block.starts_at - timedelta(minutes=10), "Upcoming slot"),
        ("slot_start", block.starts_at, "Your slot starts now"),
    )
    if block.block_type == "focus" and block.ends_at is not None:
        reminders += (("focus_checkin", block.ends_at, "How did that focus session go?"),)

    active_kinds = {kind for kind, send_at, _ in reminders if _as_utc(send_at) > now}
    for kind in _SLOT_NOTIFICATION_KINDS:
        if kind not in active_kinds:
            await cancel_by_ref(db, block.user_id, kind, block.id)
    for kind, send_at, body in reminders:
        if _as_utc(send_at) > now:
            # The focus check-in opens the Conversation (a conversation starter),
            # so its tap seeds the session-resolution turn at `/`. The lead/start
            # reminders still deep-link to the Planner for snooze/cancel.
            path = "/" if kind == "focus_checkin" else "/planner"
            await schedule(
                db,
                block.user_id,
                kind=kind,
                title=block.title,
                body=body,
                deep_link=f"{path}?slot_id={block.id}",
                send_at=send_at,
                ref_id=block.id,
            )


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


async def list_slots_for_day(db: AsyncSession, user_id: str, day: date_type) -> list[TimeBlock]:
    """Return visible day slots whose starts_at falls within the user's local day."""
    start_local, end_local = await day_bounds(db, user_id, day)
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.feedback))
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.starts_at >= start_local,
            TimeBlock.starts_at < end_local,
            TimeBlock.status.in_(["planned", "in_progress", "done", "missed"]),
        )
        .order_by(TimeBlock.starts_at)
    )
    return list(result.scalars().all())


async def start_focus_session(db: AsyncSession, user_id: str) -> tuple[TimeBlock, bool]:
    """Start one focus session, or return the user's existing active session."""
    active = await db.scalar(
        select(TimeBlock).where(TimeBlock.user_id == user_id, TimeBlock.status == "in_progress")
    )
    if active is not None:
        return active, False

    now = datetime.now(UTC)
    block = TimeBlock(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title="Focus session",
        block_type="focus",
        life_area="personal",
        source="manual",
        starts_at=now,
        ends_at=None,
        status="in_progress",
    )
    try:
        async with db.begin_nested():
            db.add(block)
            await db.flush()
    except IntegrityError:
        active = await db.scalar(
            select(TimeBlock).where(TimeBlock.user_id == user_id, TimeBlock.status == "in_progress")
        )
        if active is not None:
            return active, False
        raise
    await db.refresh(block)
    logger.info("Focus session started id=%s user=%s", block.id, user_id)
    return block, True


async def finish_focus_session(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    if block.status != "in_progress" or block.block_type != "focus":
        raise ValueError("Focus session is not running")
    block.ends_at = datetime.now(UTC)
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Focus session finished id=%s user=%s", block.id, user_id)
    return block


async def _normalize_slot_datetimes(db: AsyncSession, user_id: str, data: dict) -> None:
    """Treat offset-free planner inputs as times in the user's timezone."""
    tz = await _user_tz(db, user_id)
    for field in ("starts_at", "ends_at"):
        value = data.get(field)
        if value is not None and value.tzinfo is None:
            data[field] = value.replace(tzinfo=tz).astimezone(UTC)


async def create_slot(db: AsyncSession, user_id: str, data: dict) -> TimeBlock:
    """Create a new time slot and mirror scheduled_date to linked tasks (D-14)."""
    await _normalize_slot_datetimes(db, user_id, data)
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
    await sync_slot_notifications(db, block)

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
    if data.get("ends_at", _UNSET) is None:
        raise ValueError("ends_at is required for slot updates")
    await _normalize_slot_datetimes(db, user_id, data)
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
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Slot updated id=%s user=%s", block.id, user_id)
    return block


async def cancel_slot(
    db: AsyncSession, user_id: str, block: TimeBlock, *, reason: str | None = None
) -> TimeBlock:
    """Soft-cancel a slot (D-11/D-16). Does NOT clear linked tasks' scheduled_date."""
    block.status = "cancelled"
    block.cancellation_reason = reason
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Slot cancelled id=%s user=%s", block.id, user_id)
    return block


async def snooze_slot(
    db: AsyncSession, user_id: str, block: TimeBlock, *, now: datetime | None = None
) -> SnoozeResult:
    _assert_planned(block, "snoozed")
    block.starts_at += timedelta(minutes=10)
    block.ends_at += timedelta(minutes=10)
    block.snooze_count += 1
    await db.flush()
    await sync_slot_notifications(db, block, now=now)
    await db.refresh(block)
    logger.info("Slot snoozed id=%s user=%s count=%d", block.id, user_id, block.snooze_count)
    return SnoozeResult(block=block, recommend_replan=block.snooze_count >= 3)


def _assert_planned(block: TimeBlock, target: str) -> None:
    if block.status != "planned":
        raise ValueError(
            f"Cannot mark a {block.status} block as {target}; only planned blocks can transition."
        )


async def mark_session_done(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    _assert_planned(block, "done")
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Session marked done id=%s user=%s", block.id, user_id)
    return block


async def mark_session_missed(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    _assert_planned(block, "missed")
    block.status = "missed"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Session marked missed id=%s user=%s", block.id, user_id)
    return block


def assert_block_accepts_feedback(block: TimeBlock) -> None:
    if block.block_type not in _FEEDBACK_BLOCK_TYPES:
        raise ValueError(
            f"Feedback is only available on focus/task blocks, not {block.block_type}."
        )
    if block.status not in _FEEDBACK_STATUSES:
        raise ValueError(f"Feedback requires the session to be done or missed, not {block.status}.")


async def get_session_feedback(
    db: AsyncSession, user_id: str, block_id: str
) -> SessionFeedback | None:
    result = await db.execute(
        select(SessionFeedback).where(
            SessionFeedback.time_block_id == block_id,
            SessionFeedback.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_session_feedback(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    focus_rating: int | None = None,
    work_rating: int | None = None,
    missed_reason: str | None = None,
    note: str | None,
) -> SessionFeedback:
    assert_block_accepts_feedback(block)
    if block.status == "missed":
        if not missed_reason:
            raise ValueError("Missed sessions require a reason.")
        focus_rating = None
        work_rating = None
    else:
        if focus_rating is None or work_rating is None:
            raise ValueError("Done sessions require focus and work ratings.")
    if block.status == "done" and missed_reason is not None:
        raise ValueError("Done sessions do not accept a missed reason.")
    feedback = SessionFeedback(
        id=str(uuid.uuid4()),
        user_id=user_id,
        time_block_id=block.id,
        focus_rating=focus_rating,
        work_rating=work_rating,
        missed_reason=missed_reason,
        note=note,
    )
    db.add(feedback)
    await db.flush()
    await db.refresh(feedback)
    block.feedback = feedback
    logger.info("Session feedback created block=%s user=%s", block.id, user_id)
    return feedback


async def create_focus_checkin_feedback(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    focus_rating: int | None = None,
    work_rating: int | None = None,
    note: str | None = None,
) -> SessionFeedback:
    if block.block_type != "focus" or block.status not in ("planned", "done"):
        raise ValueError("Focus check-in is no longer actionable.")
    feedback = SessionFeedback(
        id=str(uuid.uuid4()),
        user_id=user_id,
        time_block_id=block.id,
        focus_rating=focus_rating,
        work_rating=work_rating,
        note=note,
    )
    db.add(feedback)
    await db.flush()
    await db.refresh(feedback)
    block.feedback = feedback
    return feedback


async def update_session_feedback(
    db: AsyncSession,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    focus_rating: int | None = None,
    work_rating: int | None = None,
    missed_reason: str | None = None,
    note: str | None,
) -> SessionFeedback:
    if block.status == "missed" and not missed_reason and feedback.missed_reason is None:
        raise ValueError("Missed sessions require a reason.")
    if block.status == "done" and missed_reason is not None:
        raise ValueError("Done sessions do not accept a missed reason.")
    if focus_rating is not None:
        feedback.focus_rating = focus_rating
    if work_rating is not None:
        feedback.work_rating = work_rating
    if missed_reason is not None:
        feedback.missed_reason = missed_reason
    if note is not None:
        feedback.note = note
    await db.flush()
    await db.refresh(feedback)
    return feedback


async def delete_session_feedback(db: AsyncSession, feedback: SessionFeedback) -> None:
    await db.delete(feedback)
    await db.flush()


async def extract_and_attach_learning(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    llm=None,
) -> str | None:
    if llm is None:
        from app.ai.llm import LiteLLMClient
        from app.config import settings

        llm = LiteLLMClient(model=settings.simple_model, api_key=settings.llm_api_key)

    extractor = FeedbackLearningExtractor(llm)
    block_ctx = {
        "title": block.title,
        "block_type": block.block_type,
        "effort_category": block.effort_category,
        "starts_at": block.starts_at.isoformat() if block.starts_at else None,
    }
    feedback_ctx = {
        "focus_rating": feedback.focus_rating,
        "work_rating": feedback.work_rating,
        "missed_reason": feedback.missed_reason,
        "note": feedback.note,
    }
    draft = await extractor.extract(block_ctx, feedback_ctx)
    if draft is None:
        return None

    learning = await create_learning(db, user_id, draft.model_dump(exclude={"extracted"}))
    feedback.learning_id = learning.id
    await db.flush()

    polarity = derive_polarity(feedback.focus_rating, feedback.work_rating, feedback.missed_reason)
    await create_evidence(
        db,
        user_id,
        learning.id,
        {
            "occurred_on": block.starts_at.date() if block.starts_at else date_type.today(),
            "polarity": polarity,
            "summary": (feedback.note or "Session reflection").strip()[:500],
            "quote": feedback.note,
        },
    )
    await db.flush()
    logger.info(
        "Feedback to learning attached block=%s learning=%s polarity=%s",
        block.id,
        learning.id,
        polarity,
    )
    return learning.id


async def sweep_auto_missed(
    db: AsyncSession, *, now: datetime | None = None, grace_minutes: int = AUTO_MISS_GRACE_MINUTES
) -> int:
    if now is None:
        now = datetime.now()
    cutoff = now - timedelta(minutes=grace_minutes)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.status == "planned",
            TimeBlock.block_type.in_(_AUTO_MISSABLE_TYPES),
            TimeBlock.ends_at < cutoff,
        )
    )
    blocks = list(result.scalars().all())
    for block in blocks:
        block.status = "missed"
    if blocks:
        await db.flush()
    logger.info("Auto-miss sweep flipped %d blocks (cutoff=%s)", len(blocks), cutoff.isoformat())
    return len(blocks)
