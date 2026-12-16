"""Planner domain service — slot CRUD with task-date mirroring (D-10 through D-16)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from datetime import date as date_type
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.feedback_learning_extractor import FeedbackLessonExtractor
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds, to_local, today, user_tz
from app.domains.goals.models import Goal
from app.domains.memory.service import (
    active_by_source_refs,
    forget_memory,
    remember,
    update_memory,
)
from app.domains.notifications.service import cancel_by_ref, schedule, send_focus_window
from app.domains.planner.models import (
    DELETED_STATUS,
    SessionFeedback,
    SlotSeries,
    TimeBlock,
    time_block_tasks,
)
from app.domains.planner.recurrence import (
    cadence_label,
    ensure_series_materialized,
    mask_from_weekdays,
)
from app.domains.planner.schemas import (
    MomentumDayOut,
    MomentumOut,
    MomentumSeriesEffortOut,
)
from app.domains.tasks.models import Task
from app.domains.tasks.service import plannable_tasks, schedule_task
from app.domains.tasks.whiteboard import CLOSED_STATUSES

logger = logging.getLogger(__name__)

_UNSET = object()

# Fields allowed for update via PATCH (D-15 allowlist).
_UPDATABLE_FIELDS = frozenset(
    {"title", "starts_at", "ends_at", "block_type", "effort_category", "notes"}
)

_DEFAULT_TITLES = {
    "focus": "Focus Block",
    "meeting": "Meeting",
}
_FEEDBACK_BLOCK_TYPES = ("focus",)
_FEEDBACK_STATUSES = ("planned", "done")
#: Minutes after ``ends_at`` before the end-of-slot check-in push (#209). The
#: grace keeps the ask out of the moment the block is still winding down.
CHECKIN_GRACE_MINUTES = 10
#: The single automatic prompt (#209): one tap-to-resolve check-in per planned
#: focus block, delivered as ``focus_checkin``. ``task_checkin`` is retired but
#: stays in the list so a pending row scheduled before the slot-type collapse is
#: still cancelled rather than firing for a resolved block.
_SLOT_NOTIFICATION_KINDS = ("slot_lead", "slot_start", "focus_checkin", "task_checkin")
# The longest focus session, and how far back a running one may have started.
MAX_FOCUS_SESSION_MINUTES = 24 * 60
# A focus time this close to now counts as now. The model is told the local
# minute, so it passes the current or the next one for "ending now" or "starting
# now"; such a time is pulled to the real now rather than refused.
_FOCUS_NOW_TOLERANCE = timedelta(minutes=2)


@dataclass(frozen=True)
class SnoozeResult:
    block: TimeBlock
    recommend_replan: bool


@dataclass(frozen=True)
class CompletionResult:
    slot: TimeBlock
    summary: str
    done_today: int
    planned_today: int
    milestone: str | None


@dataclass(frozen=True)
class FocusLog:
    """What recording finished focus did.

    ``absorbed`` names the existing block that *was* the reported session:
    ``"running"`` (the running session, closed as reported) or ``"planned"``
    (a planned focus slot, retimed and completed); ``None`` means a new block.
    ``prior`` is that block's state before the write (times, status, content,
    task ids) so a caller can restore it exactly; ``completion`` is the tick's
    witness when a planned slot was completed.
    """

    block: TimeBlock
    absorbed: str | None = None
    prior: dict | None = None
    completion: "CompletionResult | None" = None
    # A running session that was a different focus and keeps running.
    still_running: TimeBlock | None = None


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _covers(block: TimeBlock, now: datetime) -> bool:
    """Whether the block's time includes ``now`` (no end: still running)."""
    if block.starts_at is None or _as_utc(block.starts_at) > now:
        return False
    return block.ends_at is None or now < _as_utc(block.ends_at)


async def sync_slot_notifications(
    db: AsyncSession, block: TimeBlock, *, now: datetime | None = None
) -> None:
    """Make pending reminders exactly match the current canonical slot state.

    Any change to a focus block whose time covers now (a running session, or a
    planned block ticked, dropped, restored or moved while its window runs) also
    wakes the owner's phone with the silent ``focus_window`` push (#557), so the
    pause starts or stops at once rather than at the phone's next refresh.
    """
    now = now or datetime.now(UTC)
    if block.block_type == "focus" and _covers(block, now):
        await send_focus_window(db, block.user_id, block.id)
    if block.status != "planned":
        for kind in _SLOT_NOTIFICATION_KINDS:
            await cancel_by_ref(db, block.user_id, kind, block.id)
        return

    reminders = [
        # (kind, send_at, title, body, deep link)
        (
            "slot_lead",
            block.starts_at - timedelta(minutes=10),
            block.title,
            "Upcoming slot",
            f"/planner?slot_id={block.id}",
        ),
        (
            "slot_start",
            block.starts_at,
            block.title,
            "Your slot starts now",
            f"/planner?slot_id={block.id}",
        ),
    ]
    # Planned blocks that end without `Done` get exactly one check-in at
    # `ends_at + grace`; the tap highlights the block so the user ends it with
    # its own gesture — tick done or cancel dropped (#209). `in_progress` blocks
    # never reach here (the Finish button owns that check-in), and all-day blocks
    # have no end, so they get no push.
    if block.block_type == "focus" and block.ends_at is not None:
        tz = await user_tz(db, block.user_id)
        start_local = to_local(block.starts_at, tz).strftime("%H:%M")
        end_local = to_local(block.ends_at, tz).strftime("%H:%M")
        reminders.append(
            (
                "focus_checkin",
                block.ends_at + timedelta(minutes=CHECKIN_GRACE_MINUTES),
                f"Time's up on {block.title}",
                f"{start_local}\u2013{end_local} \u00b7 How did it go? Tap to decide.",
                f"/planner?slot_id={block.id}&action=resolve",
            )
        )

    active_kinds = {kind for kind, send_at, _, _, _ in reminders if _as_utc(send_at) > now}
    for kind in _SLOT_NOTIFICATION_KINDS:
        if kind not in active_kinds:
            await cancel_by_ref(db, block.user_id, kind, block.id)
    for kind, send_at, title, body, deep_link in reminders:
        if _as_utc(send_at) > now:
            await schedule(
                db,
                block.user_id,
                kind=kind,
                title=title,
                body=body,
                deep_link=deep_link,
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
            select(Goal).where(
                Goal.id == explicit_goal_id, Goal.user_id == user_id, Goal.deleted_at.is_(None)
            )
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
    """Fetch a single live slot by id + user_id; a deleted slot is not found."""
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.series))
        .where(
            TimeBlock.id == slot_id,
            TimeBlock.user_id == user_id,
            TimeBlock.status != DELETED_STATUS,
        )
    )
    return result.scalar_one_or_none()


async def get_deleted_slot(db: AsyncSession, user_id: str, slot_id: str) -> TimeBlock | None:
    """Fetch a deleted slot by id + user_id (the one read Undo needs)."""
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.series))
        .where(
            TimeBlock.id == slot_id,
            TimeBlock.user_id == user_id,
            TimeBlock.status == DELETED_STATUS,
        )
    )
    return result.scalar_one_or_none()


def _parse_optional_date(value) -> date_type | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date_type):
        return value
    return date_type.fromisoformat(str(value))


async def _get_series(db: AsyncSession, user_id: str, series_id: str) -> SlotSeries | None:
    result = await db.execute(
        select(SlotSeries).where(SlotSeries.id == series_id, SlotSeries.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def _local_date(db: AsyncSession, user_id: str, block: TimeBlock) -> date_type:
    tz = await user_tz(db, user_id)
    return _as_utc(block.starts_at).astimezone(tz).date()


async def _emit_day_effects(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    tasks: bool = False,
    momentum: bool = False,
) -> None:
    """Declare the caches a slot write made stale for the client to reconcile."""
    day = await _local_date(db, user_id, block)
    write_effect(EffectResource.day_plan, day.isoformat())
    if momentum:
        write_effect(EffectResource.momentum, day.isoformat())
    if tasks:
        write_effect(EffectResource.tasks)


async def _occurrence_on(
    db: AsyncSession, user_id: str, series_id: str, day: date_type, tz
) -> TimeBlock | None:
    start_local = datetime.combine(day, time(0, 0, 0), tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.series))
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id == series_id,
            TimeBlock.status != DELETED_STATUS,
            TimeBlock.starts_at >= start_local.astimezone(UTC),
            TimeBlock.starts_at < end_local.astimezone(UTC),
        )
    )
    return result.scalars().first()


async def create_series(
    db: AsyncSession,
    user_id: str,
    *,
    title: str,
    block_type: str,
    life_area: str,
    start_date: date_type,
    start_time: time,
    duration_minutes: int,
    recurrence: dict,
    source: str = "manual",
    effort_category: str | None = None,
    notes: str | None = None,
    goal_id: str | None = None,
) -> SlotSeries:
    """Persist a recurrence rule; callers materialize its occurrences."""
    freq = recurrence["freq"]
    weekdays = list(recurrence.get("weekdays") or [])
    month_day = recurrence.get("month_day")
    until = _parse_optional_date(recurrence.get("until"))
    count = recurrence.get("count")
    if freq == "weekly" and not weekdays:
        raise ValueError("Weekly repeat needs at least one weekday.")
    if freq == "monthly" and not month_day:
        raise ValueError("Monthly repeat needs a day of the month.")
    if until is not None and until < start_date:
        raise ValueError("Repeat end date must be on or after the first occurrence.")
    if count is not None and int(count) < 1:
        raise ValueError("Repeat count must be at least 1.")

    series = SlotSeries(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=title,
        block_type=block_type,
        life_area=life_area,
        effort_category=effort_category,
        notes=notes,
        goal_id=goal_id,
        source=source,
        freq=freq,
        interval=max(1, min(52, int(recurrence.get("interval") or 1))),
        dow_mask=mask_from_weekdays(weekdays) if freq == "weekly" else None,
        month_day=int(month_day) if freq == "monthly" and month_day else None,
        count=int(count) if count else None,
        start_date=start_date,
        end_date=until,
        start_time=start_time,
        duration_minutes=duration_minutes,
    )
    db.add(series)
    await db.flush()
    logger.info("Slot series created id=%s user=%s freq=%s", series.id, user_id, freq)
    return series


def _series_recurrence_dict(series: SlotSeries) -> dict:
    from app.domains.planner.recurrence import weekdays_from_mask

    return {
        "freq": series.freq,
        "interval": series.interval,
        "weekdays": weekdays_from_mask(series.dow_mask),
        "month_day": series.month_day,
        "until": series.end_date,
        "count": series.count,
    }


async def _create_recurring_slot(
    db: AsyncSession, user_id: str, data: dict, recurrence: dict
) -> TimeBlock:
    tz = await user_tz(db, user_id)
    starts_at = _as_utc(data["starts_at"])
    ends_at = _as_utc(data["ends_at"])
    local_start = starts_at.astimezone(tz)
    duration_minutes = max(1, int((ends_at - starts_at).total_seconds() // 60))
    series = await create_series(
        db,
        user_id,
        title=data["title"],
        block_type=data["block_type"],
        life_area=data["life_area"],
        source=data.get("source", "manual"),
        effort_category=data.get("effort_category"),
        notes=data.get("notes"),
        goal_id=data.get("goal_id"),
        start_date=local_start.date(),
        start_time=local_start.time().replace(tzinfo=None, second=0, microsecond=0),
        duration_minutes=duration_minutes,
        recurrence=recurrence,
    )
    await ensure_series_materialized(db, user_id, series.start_date)
    block = await _occurrence_on(db, user_id, series.id, series.start_date, tz)
    if block is None:
        raise ValueError("Could not materialize the first occurrence.")
    return block


def _series_timing(series: SlotSeries) -> tuple:
    return (
        series.freq,
        series.interval,
        series.dow_mask,
        series.month_day,
        series.start_time,
        series.duration_minutes,
    )


def _apply_series_rule(series: SlotSeries, recurrence: dict) -> None:
    freq = recurrence["freq"]
    weekdays = list(recurrence.get("weekdays") or [])
    month_day = recurrence.get("month_day")
    if freq == "weekly" and not weekdays:
        raise ValueError("Weekly repeat needs at least one weekday.")
    if freq == "monthly" and not month_day:
        raise ValueError("Monthly repeat needs a day of the month.")
    series.freq = freq
    series.interval = max(1, min(52, int(recurrence.get("interval") or 1)))
    series.dow_mask = mask_from_weekdays(weekdays) if freq == "weekly" else None
    series.month_day = int(month_day) if freq == "monthly" and month_day else None
    until = _parse_optional_date(recurrence.get("until"))
    series.end_date = until
    count = recurrence.get("count")
    series.count = int(count) if count else None


def _apply_series_metadata(series: SlotSeries, data: dict) -> None:
    for field in ("title", "block_type", "life_area", "effort_category", "notes", "goal_id"):
        if field in data and data[field] is not None:
            setattr(series, field, data[field])


async def _delete_future_planned_from(
    db: AsyncSession, user_id: str, series: SlotSeries, from_date: date_type
) -> int:
    start_utc, _ = await day_bounds(db, user_id, from_date)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id == series.id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= start_utc,
        )
    )
    blocks = list(result.scalars().all())
    for block in blocks:
        for kind in _SLOT_NOTIFICATION_KINDS:
            await cancel_by_ref(db, user_id, kind, block.id)
        await db.delete(block)
    await db.flush()
    return len(blocks)


async def _carry_deleted_days(
    db: AsyncSession,
    user_id: str,
    series: SlotSeries,
    new_series: SlotSeries,
    from_date: date_type,
) -> None:
    """Move the old series' deleted occurrences from ``from_date`` onto its split.

    A ``following`` edit continues the repeat as a new series; the days the
    owner deleted in that range must stay deleted there too, so their tombstones
    follow (the materializer skips a day that holds one).
    """
    start_utc, _ = await day_bounds(db, user_id, from_date)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id == series.id,
            TimeBlock.status == DELETED_STATUS,
            TimeBlock.starts_at >= start_utc,
        )
    )
    for block in result.scalars().all():
        block.series_id = new_series.id
    await db.flush()


async def _update_future_planned_metadata(
    db: AsyncSession, user_id: str, series: SlotSeries, from_date: date_type
) -> None:
    start_utc, _ = await day_bounds(db, user_id, from_date)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id == series.id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= start_utc,
        )
    )
    for block in result.scalars().all():
        block.title = series.title
        block.block_type = series.block_type
        block.life_area = series.life_area
        block.effort_category = series.effort_category
        block.notes = series.notes
        block.goal_id = series.goal_id
    await db.flush()


async def update_series(
    db: AsyncSession,
    user_id: str,
    series: SlotSeries,
    *,
    data: dict,
    recurrence: dict | None,
    occurrence_date: date_type,
) -> SlotSeries:
    """Apply an ``all`` scope edit to a series and its future occurrences."""
    tz = await user_tz(db, user_id)
    timing_before = _series_timing(series)
    _apply_series_metadata(series, data)
    if recurrence:
        _apply_series_rule(series, recurrence)
    if data.get("starts_at") is not None:
        local = _as_utc(data["starts_at"]).astimezone(tz)
        series.start_time = local.time().replace(tzinfo=None, second=0, microsecond=0)
        if data.get("ends_at") is not None:
            duration = (_as_utc(data["ends_at"]) - _as_utc(data["starts_at"])).total_seconds()
            series.duration_minutes = max(1, int(duration // 60))
    timing_after = _series_timing(series)
    if timing_after != timing_before:
        await _delete_future_planned_from(db, user_id, series, occurrence_date)
        series.materialized_through = occurrence_date - timedelta(days=1)
    else:
        await _update_future_planned_metadata(db, user_id, series, occurrence_date)
    await db.flush()
    through = max(occurrence_date, await today(db, user_id) + timedelta(days=2))
    await ensure_series_materialized(db, user_id, through)
    await db.refresh(series)
    logger.info("Slot series updated id=%s user=%s scope=all", series.id, user_id)
    return series


async def _split_series(
    db: AsyncSession,
    user_id: str,
    series: SlotSeries,
    block: TimeBlock,
    occurrence_date: date_type,
    data: dict,
    recurrence: dict | None,
) -> TimeBlock:
    tz = await user_tz(db, user_id)
    starts_at = (
        _as_utc(data["starts_at"])
        if data.get("starts_at") is not None
        else _as_utc(block.starts_at)
    )
    ends_at = data.get("ends_at")
    if ends_at is not None:
        ends_at = _as_utc(ends_at)
    elif block.ends_at is not None:
        ends_at = _as_utc(block.ends_at)
    duration = (
        max(1, int((ends_at - starts_at).total_seconds() // 60))
        if ends_at is not None
        else series.duration_minutes
    )
    local_start = starts_at.astimezone(tz)
    new_series = await create_series(
        db,
        user_id,
        title=data.get("title") if data.get("title") is not None else series.title,
        block_type=data.get("block_type") or series.block_type,
        life_area=data.get("life_area") or series.life_area,
        source=series.source,
        effort_category=data.get("effort_category", series.effort_category),
        notes=data.get("notes", series.notes),
        goal_id=data.get("goal_id", series.goal_id),
        start_date=occurrence_date,
        start_time=local_start.time().replace(tzinfo=None, second=0, microsecond=0),
        duration_minutes=duration,
        recurrence=recurrence or _series_recurrence_dict(series),
    )
    series.end_date = occurrence_date - timedelta(days=1)
    await db.flush()
    await _delete_future_planned_from(db, user_id, series, occurrence_date)
    await _carry_deleted_days(db, user_id, series, new_series, occurrence_date)
    through = max(occurrence_date, await today(db, user_id) + timedelta(days=2))
    await ensure_series_materialized(db, user_id, through)
    new_block = await _occurrence_on(db, user_id, new_series.id, occurrence_date, tz)
    logger.info("Slot series split id=%s user=%s at=%s", series.id, user_id, occurrence_date)
    return new_block or block


async def _convert_to_series(
    db: AsyncSession, user_id: str, block: TimeBlock, data: dict, recurrence: dict
) -> TimeBlock:
    if data:
        await update_slot(db, user_id, block, data)
    tz = await user_tz(db, user_id)
    local_start = _as_utc(block.starts_at).astimezone(tz)
    if block.ends_at is not None:
        local_end = _as_utc(block.ends_at).astimezone(tz)
        duration = max(1, int((local_end - local_start).total_seconds() // 60))
    else:
        duration = 30
    series = await create_series(
        db,
        user_id,
        title=block.title,
        block_type=block.block_type,
        life_area=block.life_area,
        source=block.source,
        effort_category=block.effort_category,
        notes=block.notes,
        goal_id=block.goal_id,
        start_date=local_start.date(),
        start_time=local_start.time().replace(tzinfo=None, second=0, microsecond=0),
        duration_minutes=duration,
        recurrence=recurrence,
    )
    block.series_id = series.id
    await db.flush()
    await ensure_series_materialized(db, user_id, series.start_date)
    await db.refresh(block)
    logger.info("Slot converted to series id=%s series=%s user=%s", block.id, series.id, user_id)
    return block


async def detach_occurrence(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Detach one occurrence from its series, leaving it a standalone slot."""
    block.series_id = None
    await db.flush()
    logger.info("Slot occurrence detached id=%s user=%s", block.id, user_id)
    return block


async def update_occurrence_with_scope(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    data: dict,
    recurrence: dict | None,
    scope: str | None,
    clear_recurrence: bool,
    occurrence_date: date_type,
) -> TimeBlock:
    """Route a slot edit through its recurrence scope (this/following/all)."""
    scope = scope or ("all" if recurrence else "this")
    if block.series_id is None:
        if scope in ("following", "all"):
            raise ValueError("This slot isn't part of a repeating series.")
        if recurrence:
            return await _convert_to_series(db, user_id, block, data, recurrence)
        if data:
            return await update_slot(db, user_id, block, data)
        return block

    if clear_recurrence or scope == "this":
        await detach_occurrence(db, user_id, block)
        if data:
            return await update_slot(db, user_id, block, data)
        await db.refresh(block)
        return block

    series = await _get_series(db, user_id, block.series_id)
    if series is None:
        block.series_id = None
        await db.flush()
        return await update_slot(db, user_id, block, data) if data else block

    if scope == "all":
        await update_series(
            db,
            user_id,
            series,
            data=data,
            recurrence=recurrence,
            occurrence_date=occurrence_date,
        )
        tz = await user_tz(db, user_id)
        refreshed = await _occurrence_on(db, user_id, series.id, occurrence_date, tz)
        return refreshed or block

    if scope == "following":
        return await _split_series(db, user_id, series, block, occurrence_date, data, recurrence)
    return block


async def delete_series(db: AsyncSession, user_id: str, series: SlotSeries) -> int:
    """Delete a series: future planned occurrences go, past ones become one-offs."""
    now = datetime.now(UTC)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id == series.id,
            TimeBlock.status == "planned",
            TimeBlock.starts_at >= now,
        )
    )
    future = list(result.scalars().all())
    for block in future:
        for kind in _SLOT_NOTIFICATION_KINDS:
            await cancel_by_ref(db, user_id, kind, block.id)
        await db.delete(block)
    remaining = await db.execute(
        select(TimeBlock).where(TimeBlock.user_id == user_id, TimeBlock.series_id == series.id)
    )
    for block in remaining.scalars().all():
        block.series_id = None
    await db.flush()
    await db.delete(series)
    await db.flush()
    logger.info("Slot series deleted id=%s user=%s future=%d", series.id, user_id, len(future))
    return len(future)


async def end_series_from(db: AsyncSession, user_id: str, block: TimeBlock, *, scope: str) -> None:
    """End the repeat at ``block``: ``following`` stops it there, ``all`` removes it.

    ``following`` ends the series the day before this occurrence and removes the
    later planned occurrences; ``all`` deletes the series (future planned
    occurrences go, past ones stay as one-offs). The occurrence itself is left
    as its caller wrote it: the cancel gesture keeps it as a drop, a delete has
    already removed it. A slot that is not part of a series is a ``ValueError``.
    """
    if scope not in ("following", "all"):
        raise ValueError(f"Unknown series scope '{scope}'.")
    if block.series_id is None:
        raise ValueError("This slot isn't part of a repeating series.")
    series = await _get_series(db, user_id, block.series_id)
    if series is None:
        return
    if scope == "all":
        await delete_series(db, user_id, series)
    else:
        occurrence_date = await _local_date(db, user_id, block)
        series.end_date = occurrence_date - timedelta(days=1)
        await db.flush()
        await _delete_future_planned_from(db, user_id, series, occurrence_date)
        logger.info("Slot series ended id=%s user=%s at=%s", series.id, user_id, occurrence_date)
    # Series-wide changes touch occurrences across days; declare the whole
    # day-plan namespace rather than guessing which days changed.
    write_effect(EffectResource.day_plan)


async def _emit_removal_effects(db: AsyncSession, user_id: str, block: TimeBlock) -> None:
    """A slot leaving or rejoining the record dirties every surface that counts it."""
    await _emit_day_effects(db, user_id, block, tasks=bool(block.tasks), momentum=True)
    # The coaching day loop and the Focus page read the same blocks.
    write_effect(EffectResource.coaching)
    write_effect(EffectResource.mental)


async def delete_slot(
    db: AsyncSession, user_id: str, block: TimeBlock, *, scope: str = "this"
) -> TimeBlock:
    """Delete a slot: it should never have existed (ADR-0064).

    Unlike ``cancel_slot`` (a record that the slot did not happen, counted as a
    drop), a deleted slot leaves every surface: the day grid, the coaching day
    loop, focus trends, momentum and the phone. Any status can be deleted,
    including a done focus session logged by mistake and the running session.

    The row stays as a tombstone with ``status="deleted"`` and the status it had
    in ``status_before_delete``, so ``restore_deleted_slot`` can undo it and a
    deleted series occurrence is never re-materialized. Pending reminders are
    cancelled; a running (or currently covering) focus block sends the
    ``focus_window`` hook so the phone stops its pause at once. Linked tasks keep
    their links and scheduled day. ``following``/``all`` also end the series
    through ``end_series_from``; a slot outside a series rejects them
    (``ValueError``) before anything is written.
    """
    scope = scope or "this"
    if scope not in ("this", "following", "all"):
        raise ValueError(f"Unknown delete scope '{scope}'.")
    if scope != "this" and block.series_id is None:
        raise ValueError("This slot isn't part of a repeating series.")
    if block.status == DELETED_STATUS:
        return block

    was_running = block.status == "in_progress"
    block.status_before_delete = block.status
    block.status = DELETED_STATUS
    await db.flush()
    now = datetime.now(UTC)
    # Cancels every pending reminder; a focus block whose time covers now also
    # wakes the phone's pause watcher.
    await sync_slot_notifications(db, block, now=now)
    if was_running and not (block.block_type == "focus" and _covers(block, now)):
        # A running session past its planned end is still the one the phone
        # watches: tell it the session is gone.
        await send_focus_window(db, user_id, block.id)
    if scope != "this":
        await end_series_from(db, user_id, block, scope=scope)
    await db.refresh(block)
    logger.info(
        "Slot deleted id=%s user=%s scope=%s was=%s",
        block.id,
        user_id,
        scope,
        block.status_before_delete,
    )
    await _emit_removal_effects(db, user_id, block)
    return block


async def restore_deleted_slot(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Undo a delete: the slot comes back with the status it had.

    The reminders are rescheduled through ``sync_slot_notifications`` and the
    same surfaces are declared stale. A session deleted while it ran comes back
    running, unless another session started since; then it is a ``ValueError``
    (the one-running invariant), and the slot stays deleted.
    """
    if block.status != DELETED_STATUS:
        return block
    status = block.status_before_delete or "planned"
    if status == "in_progress" and await get_running_focus(db, user_id) is not None:
        raise ValueError(
            "Another focus session is running; finish it before bringing this one back."
        )
    block.status = status
    block.status_before_delete = None
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        # Another writer started a session between the check and the write; the
        # savepoint rolled back, so reload the row as it still is (deleted).
        await db.refresh(block)
        raise ValueError(
            "Another focus session is running; finish it before bringing this one back."
        ) from exc
    now = datetime.now(UTC)
    await sync_slot_notifications(db, block, now=now)
    if status == "in_progress" and not (block.block_type == "focus" and _covers(block, now)):
        await send_focus_window(db, user_id, block.id)
    await db.refresh(block)
    logger.info("Slot undeleted id=%s user=%s status=%s", block.id, user_id, block.status)
    await _emit_removal_effects(db, user_id, block)
    return block


async def list_slots_for_day(
    db: AsyncSession, user_id: str, day: date_type, *, include_cancelled: bool = False
) -> list[TimeBlock]:
    """Return visible day slots whose starts_at falls within the user's local day.

    ``include_cancelled`` widens the read for surfaces that show how the day
    ended (the coaching day review); the planner's own grid keeps cancelled
    blocks out of the plan.
    """
    start_local, end_local = await day_bounds(db, user_id, day)
    statuses = ["planned", "in_progress", "done"]
    if include_cancelled:
        statuses.append("cancelled")
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.feedback), selectinload(TimeBlock.series))
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.starts_at >= start_local,
            TimeBlock.starts_at < end_local,
            TimeBlock.status.in_(statuses),
        )
        .order_by(TimeBlock.starts_at)
    )
    return list(result.scalars().all())


async def list_due_tasks(db: AsyncSession, user_id: str) -> list[Task]:
    """Open tasks the Android Today tab lists as due (#141).

    A thin wrapper over the tasks domain's canonical day read
    (``tasks.service.plannable_tasks``) — the same read behind the web planner's
    unscheduled rail — so the two surfaces share one predicate and one order.

    The threshold semantics are the web planner's (canonical): a task is owed by
    a day when it is unscheduled and still awaiting work, or when its due or
    scheduled date is *before* that day. A task scheduled for today is part of
    today's plan, not owed by it, so the Today tab no longer lists it (the
    device read used to be inclusive: ``<=``).
    """
    return await plannable_tasks(db, user_id, await today(db, user_id))


async def get_running_focus(db: AsyncSession, user_id: str) -> TimeBlock | None:
    """The user's one running focus session, if any (partial unique index)."""
    return await db.scalar(
        select(TimeBlock).where(TimeBlock.user_id == user_id, TimeBlock.status == "in_progress")
    )


async def _link_tasks_to_session(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    task_ids: list[str],
    *,
    add: bool,
) -> list[Task]:
    """Apply a session's task links.

    ``add`` unions the requested ids with the links already attached (the
    "also add X to the session I'm running" gesture); otherwise the ids are the
    whole set. Duplicates are dropped; the junction stores no order, so callers
    must not rely on the requested order. The seam ignores unknown/foreign ids
    the same way ``create_slot`` does, and it mirrors each task's scheduled day
    (D-14).
    """
    tz = await user_tz(db, user_id)
    wanted = list(task_ids)
    if add:
        await db.refresh(block, ["tasks"])
        wanted = [task.id for task in block.tasks] + wanted
    ordered: list[str] = []
    seen: set[str] = set()
    for task_id in wanted:
        if task_id not in seen:
            seen.add(task_id)
            ordered.append(task_id)
    return await _replace_occurrence_tasks(db, user_id, block, ordered, tz)


async def _resume_running_session(
    db: AsyncSession,
    user_id: str,
    active: TimeBlock,
    task_ids: list[str] | None,
) -> TimeBlock:
    """Keep the one running session; add the requested tasks to it."""
    if task_ids:
        await _link_tasks_to_session(db, user_id, active, task_ids, add=True)
        # The junction was written through Core statements, so reload the
        # relationship (and the rest) before a caller serialises the block.
        await db.refresh(active)
    await _emit_day_effects(db, user_id, active, tasks=bool(task_ids))
    return active


class FocusTimeError(ValueError):
    """A focus write whose time belongs to another tense's tool.

    The message names the tool that fits, so the Assistant can retry with it.
    """


def _hhmm(value: datetime, tz: ZoneInfo) -> str:
    return to_local(_as_utc(value), tz).strftime("%H:%M")


async def _as_user_utc(db: AsyncSession, user_id: str, value: datetime | None) -> datetime | None:
    """An offset-free time is the user's local wall clock; return it in UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=await user_tz(db, user_id))
    return value.astimezone(UTC)


async def _focus_start_time(
    db: AsyncSession,
    user_id: str,
    *,
    started_at: datetime | None,
    duration_minutes: int | None,
    now: datetime,
) -> datetime:
    """When a running session began: now, or an earlier start the user gave.

    "I started at 11:45 and I'm still going" is a running session that began
    earlier. A start in the future is a plan, and a start plus a length that has
    already run out is finished focus; both are refused with the tool to use.
    """
    start = await _as_user_utc(db, user_id, started_at)
    if start is None or start > now:
        if start is not None and start > now + _FOCUS_NOW_TOLERANCE:
            tz = await user_tz(db, user_id)
            raise FocusTimeError(
                f"That start ({_hhmm(start, tz)}) is later than now ({_hhmm(now, tz)}). "
                "To plan a later session use planner__create_slot."
            )
        return now
    if now - start > timedelta(minutes=MAX_FOCUS_SESSION_MINUTES):
        raise ValueError("A running focus session can't have started more than 24 hours ago.")
    if duration_minutes and start + timedelta(minutes=duration_minutes) <= now:
        tz = await user_tz(db, user_id)
        end = start + timedelta(minutes=duration_minutes)
        raise FocusTimeError(
            f"{_hhmm(start, tz)}–{_hhmm(end, tz)} has already ended, so it is finished "
            "focus, not a running session. Record it with planner__finish_focus."
        )
    return start


async def start_focus_session(
    db: AsyncSession,
    user_id: str,
    *,
    task_ids: list[str] | None = None,
    duration_minutes: int | None = None,
    started_at: datetime | None = None,
    title: str | None = None,
    life_area: str | None = None,
    now: datetime | None = None,
) -> tuple[TimeBlock, bool]:
    """Start the one running focus session, or return the one already running.

    The present tense: focus happening now. ``started_at`` backdates the start
    ("I started at 11:45, still going"; offset-free means user-local), and
    ``duration_minutes`` keeps the asked-for length as the planned end
    ("start a 25 minute focus session"); Finish stamps the real one. ``title``
    and ``life_area`` say what the session is (default ``Focus session`` /
    ``personal``).

    A session already running keeps its own start, end, title and life area;
    ``task_ids`` are then **added** to it (never a second block — there is only
    ever one ``in_progress`` slot). A new session starts with them attached.
    """
    active = await get_running_focus(db, user_id)
    if active is not None:
        return await _resume_running_session(db, user_id, active, task_ids), False

    resolved_now = _as_utc(now) if now is not None else datetime.now(UTC)
    starts_at = await _focus_start_time(
        db, user_id, started_at=started_at, duration_minutes=duration_minutes, now=resolved_now
    )
    block = TimeBlock(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=_normalize_title(title) or "Focus session",
        block_type="focus",
        life_area=life_area or "personal",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=duration_minutes) if duration_minutes else None,
        status="in_progress",
    )
    try:
        async with db.begin_nested():
            db.add(block)
            await db.flush()
    except IntegrityError:
        # Another writer won the one-running-session index between our read and
        # our insert; keep their session and add the tasks to it.
        active = await get_running_focus(db, user_id)
        if active is not None:
            return await _resume_running_session(db, user_id, active, task_ids), False
        raise
    if task_ids:
        await _link_tasks_to_session(db, user_id, block, task_ids, add=False)
    await db.refresh(block)
    await send_focus_window(db, user_id, block.id)
    logger.info("Focus session started id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, tasks=bool(task_ids))
    return block, True


async def undo_start_focus(db: AsyncSession, user_id: str, block_id: str) -> bool:
    """Take back a focus start: delete the running session it created.

    The inverse of ``start_focus_session`` and the one owner of the un-start
    policy. Only an ``in_progress`` block is removed, so an unknown or
    already-finished block is an idempotent no-op for the hidden
    ``planner.undo_focus_start`` capability. The domain's reminder resync drops
    any pending notifications referencing the block, and the day's ``dayPlan``
    Effect is declared exactly as the forward write does, so the client cache
    reconciles after the undo too.
    """
    block = await get_slot(db, user_id, block_id)
    if block is None or block.status != "in_progress":
        return False
    await sync_slot_notifications(db, block)
    await send_focus_window(db, user_id, block.id)
    await db.delete(block)
    await db.flush()
    logger.info("Focus session un-started id=%s user=%s", block_id, user_id)
    await _emit_day_effects(db, user_id, block)
    return True


async def finish_focus_session(
    db: AsyncSession, user_id: str, block: TimeBlock, *, ended_at: datetime | None = None
) -> TimeBlock:
    """End the running session: stamp its end (now, or ``ended_at``) and mark it done."""
    if block.status != "in_progress" or block.block_type != "focus":
        raise ValueError("Focus session is not running")
    block.ends_at = _as_utc(ended_at) if ended_at is not None else datetime.now(UTC)
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await send_focus_window(db, user_id, block.id)
    await db.refresh(block)
    logger.info("Focus session finished id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def _finished_focus_window(
    db: AsyncSession,
    user_id: str,
    *,
    duration: int | None,
    starts_at: datetime | None,
    ends_at: datetime | None,
    now: datetime,
) -> tuple[datetime, datetime]:
    """The window of focus the user already did, in UTC.

    The past tense's rules: a length alone ends now ("I just finished 30 mins"),
    a start alone runs until now ("since 10:15"), a start or an end with a
    length is as given, and two times are as given (a length must agree). A
    window that ends after now is not finished focus and is refused with the
    tools that fit; an end within ``_FOCUS_NOW_TOLERANCE`` of now is now.
    """
    if duration is not None and not 1 <= duration <= MAX_FOCUS_SESSION_MINUTES:
        raise ValueError("A focus session must be between 1 minute and 24 hours.")
    length = timedelta(minutes=duration) if duration is not None else None
    if starts_at is not None and ends_at is not None:
        if ends_at <= starts_at:
            raise ValueError("A focus session must end after it starts.")
        actual = int((ends_at - starts_at).total_seconds() // 60)
        if duration is not None and abs(actual - duration) > 1:
            raise ValueError(
                f"That window is {actual} minutes, not the {duration} minutes given. "
                "Pass the times or the duration, and make them agree."
            )
    elif starts_at is not None:
        ends_at = starts_at + length if length is not None else now
    elif ends_at is not None:
        if length is None:
            raise ValueError("Give how long it lasted (duration_minutes) with the end time.")
        starts_at = ends_at - length
    elif length is not None:
        ends_at = now
        starts_at = now - length
    else:
        raise ValueError(
            "Give how long it lasted (duration_minutes) or when it started (starts_at)."
        )

    if ends_at > now + _FOCUS_NOW_TOLERANCE:
        tz = await user_tz(db, user_id)
        raise FocusTimeError(
            f"That session ends at {_hhmm(ends_at, tz)}, after now ({_hhmm(now, tz)}); "
            "planner__finish_focus only records focus that is over. If the user is "
            "focusing now use planner__start_focus (started_at for an earlier start); "
            "to plan a later session use planner__create_slot."
        )
    # An end a minute or two ahead is "now" (the start the user gave stays put).
    ends_at = min(ends_at, now)
    if ends_at <= starts_at:
        raise ValueError("A focus session must end after it starts.")
    return starts_at, ends_at


# How much of the reported time an existing block must share before it *is* the
# reported session (ADR-0065). Half, both ways for a plan: less than that and the
# two are different focus that merely touch, e.g. a session started two minutes
# ago is not "the 30 minutes I just finished", and a 09:00-09:30 log is not the
# 09:25-11:00 "Deep work" plan.
_SAME_FOCUS_SHARE = 0.5


def _overlap(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> timedelta:
    return max(timedelta(0), min(end_a, end_b) - max(start_a, start_b))


def _covers_most_of(
    block_start: datetime, block_end: datetime, starts_at: datetime, ends_at: datetime
) -> bool:
    """Whether a block shares at least half of the reported window."""
    return _overlap(block_start, block_end, starts_at, ends_at) >= (
        (ends_at - starts_at) * _SAME_FOCUS_SHARE
    )


async def _content_changes(db: AsyncSession, user_id: str, data: dict) -> dict:
    """The content a log puts on an existing block, validated before any write."""
    changes: dict = {}
    title = _normalize_title(data.get("title"))
    if title:
        changes["title"] = title
    for field in ("life_area", "effort_category", "notes"):
        if data.get(field) is not None:
            changes[field] = data[field]
    if data.get("goal_id") is not None:
        changes["goal_id"] = await _resolve_goal_id(
            db, user_id, explicit_goal_id=data["goal_id"], tasks=[]
        )
    return changes


async def _close_running_as_logged(
    db: AsyncSession,
    user_id: str,
    running: TimeBlock,
    changes: dict,
    task_ids: list[str],
    starts_at: datetime,
    ends_at: datetime,
) -> TimeBlock:
    """Close the running session as the focus the user just reported.

    Its window becomes the stated one; validated ``changes`` (title, life area,
    effort, notes, goal) replace its own (nothing is derived from the tasks, as
    for any running session), and the given tasks are added to the ones it holds.
    """
    for field, value in changes.items():
        setattr(running, field, value)
    running.starts_at = starts_at
    await db.flush()
    if task_ids:
        await _link_tasks_to_session(db, user_id, running, task_ids, add=True)
    block = await finish_focus_session(db, user_id, running, ended_at=ends_at)
    logger.info("Focus session logged over the running one id=%s user=%s", block.id, user_id)
    return block


async def _block_state(db: AsyncSession, block: TimeBlock) -> dict:
    """A block's restorable state before a log absorbs it (for an exact undo)."""
    await db.refresh(block, ["tasks"])
    return {
        "status": block.status,
        "starts_at": block.starts_at,
        "ends_at": block.ends_at,
        "title": block.title,
        "life_area": block.life_area,
        "effort_category": block.effort_category,
        "notes": block.notes,
        "goal_id": block.goal_id,
        "task_ids": [task.id for task in block.tasks],
    }


async def _matching_planned_focus(
    db: AsyncSession, user_id: str, starts_at: datetime, ends_at: datetime
) -> TimeBlock | None:
    """The planned focus slot that *is* a reported window, if any.

    Only ``focus`` blocks still ``planned`` match (a meeting is never the
    session; a done, cancelled or deleted block is already answered), and only
    when the two share at least half of each: half of the reported time, so a
    log is not a sliver of a long plan, and half of the slot, so most of what
    was planned was done. Of those, the largest overlap wins; a tie goes to the
    slot that starts first.
    """
    candidates = (
        await db.scalars(
            select(TimeBlock).where(
                TimeBlock.user_id == user_id,
                TimeBlock.block_type == "focus",
                TimeBlock.status == "planned",
                TimeBlock.ends_at.is_not(None),
                TimeBlock.starts_at < ends_at,
                TimeBlock.ends_at > starts_at,
            )
        )
    ).all()

    def shared(block: TimeBlock) -> timedelta:
        return _overlap(_as_utc(block.starts_at), _as_utc(block.ends_at), starts_at, ends_at)

    def same_focus(block: TimeBlock) -> bool:
        slot_length = _as_utc(block.ends_at) - _as_utc(block.starts_at)
        return (
            _covers_most_of(_as_utc(block.starts_at), _as_utc(block.ends_at), starts_at, ends_at)
            and shared(block) >= slot_length * _SAME_FOCUS_SHARE
        )

    return max(
        (block for block in candidates if same_focus(block)),
        key=lambda block: (shared(block), -_as_utc(block.starts_at).timestamp()),
        default=None,
    )


async def _complete_planned_as_logged(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    changes: dict,
    task_ids: list[str],
    starts_at: datetime,
    ends_at: datetime,
) -> CompletionResult:
    """Complete a planned focus slot as the focus the user just reported.

    It moves to the stated window and takes the validated ``changes`` (its own
    title and the rest otherwise; nothing is re-derived), the given tasks are
    added, and then the ordinary tick (``complete_slot``) marks it done, so the
    witness, momentum and check-in cancellation are exactly a tick's.
    """
    for field, value in changes.items():
        setattr(block, field, value)
    block.starts_at = starts_at
    block.ends_at = ends_at
    await db.flush()
    if task_ids:
        await _link_tasks_to_session(db, user_id, block, task_ids, add=True)
    elif block.tasks:
        # The slot may have moved day; its open tasks follow it (D-14).
        await _mirror_task_days(db, block.tasks, block.starts_at, await user_tz(db, user_id))
    completion = await complete_slot(db, user_id, block)
    logger.info("Focus session logged over a planned slot id=%s user=%s", block.id, user_id)
    return completion


async def _named_focus_target(db: AsyncSession, user_id: str, block_id: str) -> TimeBlock:
    """The block a log names explicitly; only a running or planned focus block fits."""
    block = await get_slot(db, user_id, block_id)
    if block is None:
        raise ValueError(f"Slot '{block_id}' was not found.")
    if block.block_type != "focus" or block.status not in ("in_progress", "planned"):
        raise ValueError(
            f"'{block.title}' is a {block.status} {block.block_type} block; only a running "
            "or planned focus block can be recorded as finished focus. Omit block_id to "
            "record a new session."
        )
    return block


async def log_focus_session(
    db: AsyncSession,
    user_id: str,
    data: dict,
    *,
    block_id: str | None = None,
    now: datetime | None = None,
) -> FocusLog:
    """Record focus the user already did as one ``done`` focus block.

    The past tense, and the only one: the result is always ``done`` and never
    running or planned. ``data`` carries ``duration_minutes`` and/or
    ``starts_at`` / ``ends_at`` (offset-free values are user-local; see
    ``_finished_focus_window`` for how they combine) plus the ordinary slot
    content (title, life area, effort, notes, tasks, goal). Everything that can
    refuse the call is checked before the first write.

    ``block_id`` names the block that was the session: a running one is closed
    as the window, a planned focus slot is completed as it, anything else is
    refused. Without it, focus never overlaps itself (ADR-0065):

    - A running session that covers at least half of the window **is** that
      session (it began at or near the reported start: a forgotten timer, or one
      started late) and is closed as the window. One that covers less (started
      just now, for the next thing) keeps running, and the record ends where it
      began, so the two never overlap.
    - Otherwise a planned focus slot sharing at least half of the window and half
      of its own length is the session and is completed as it (largest overlap
      wins; meetings never match). Slots that only touch the window are left.
    - Otherwise a new ``done`` block is created.

    An existing block keeps its own title unless one is given; tasks are added.
    """
    resolved_now = _as_utc(now) if now is not None else datetime.now(UTC)
    data = dict(data)
    duration = data.pop("duration_minutes", None)
    starts_at = await _as_user_utc(db, user_id, data.pop("starts_at", None))
    ends_at = await _as_user_utc(db, user_id, data.pop("ends_at", None))
    starts_at, ends_at = await _finished_focus_window(
        db, user_id, duration=duration, starts_at=starts_at, ends_at=ends_at, now=resolved_now
    )
    changes = await _content_changes(db, user_id, data)
    task_ids = list(data.get("task_ids") or [])

    if block_id is not None:
        target = await _named_focus_target(db, user_id, block_id)
        prior = await _block_state(db, target)
        if target.status == "in_progress":
            block = await _close_running_as_logged(
                db, user_id, target, changes, task_ids, starts_at, ends_at
            )
            return FocusLog(block=block, absorbed="running", prior=prior)
        completion = await _complete_planned_as_logged(
            db, user_id, target, changes, task_ids, starts_at, ends_at
        )
        return FocusLog(
            block=completion.slot, absorbed="planned", prior=prior, completion=completion
        )

    running = await get_running_focus(db, user_id)
    still_running: TimeBlock | None = None
    if running is not None and running.block_type == "focus":
        running_start = _as_utc(running.starts_at)
        if _covers_most_of(running_start, resolved_now, starts_at, ends_at):
            prior = await _block_state(db, running)
            block = await _close_running_as_logged(
                db, user_id, running, changes, task_ids, starts_at, ends_at
            )
            return FocusLog(block=block, absorbed="running", prior=prior)
        still_running = running
        if running_start < ends_at:
            # A different, later focus: the reported one ended where it began.
            ends_at = running_start

    planned = await _matching_planned_focus(db, user_id, starts_at, ends_at)
    if planned is not None:
        prior = await _block_state(db, planned)
        completion = await _complete_planned_as_logged(
            db, user_id, planned, changes, task_ids, starts_at, ends_at
        )
        return FocusLog(
            block=completion.slot,
            absorbed="planned",
            prior=prior,
            completion=completion,
            still_running=still_running,
        )

    data["starts_at"] = starts_at
    data["ends_at"] = ends_at
    data["block_type"] = "focus"
    data.setdefault("source", "manual")
    if not (data.get("title") or "").strip():
        data["title"] = "Focus session"
    block = await create_slot(db, user_id, data)
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Focus session logged id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return FocusLog(block=block, still_running=still_running)


async def _normalize_slot_datetimes(db: AsyncSession, user_id: str, data: dict) -> None:
    """Store planner inputs as UTC instants.

    An offset-free time is the user's local wall clock; a time with an offset is
    converted too, because the column keeps no offset: "15:00+05:30" stored as
    is would read back as 15:00 UTC (staging, 2026-12-16).
    """
    for field in ("starts_at", "ends_at"):
        value = data.get(field)
        if value is not None:
            data[field] = await _as_user_utc(db, user_id, value)


async def create_slot(db: AsyncSession, user_id: str, data: dict) -> TimeBlock:
    """Create a new time slot and mirror scheduled_date to linked tasks (D-14)."""
    await _normalize_slot_datetimes(db, user_id, data)
    recurrence = data.pop("recurrence", None)
    task_ids: list[str] = data.pop("task_ids", [])
    if recurrence and task_ids:
        raise ValueError(
            "Recurring slots can't link tasks at creation. Create the repeat first, "
            "then add tasks to a single occurrence."
        )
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
    if recurrence:
        return await _create_recurring_slot(db, user_id, data, recurrence)

    block = TimeBlock(id=str(uuid.uuid4()), user_id=user_id, **data)
    db.add(block)
    await db.flush()
    await sync_slot_notifications(db, block)

    tz = await user_tz(db, user_id)
    if tasks:
        # Validate task ownership and insert junction rows.
        for task in tasks:
            await db.execute(
                time_block_tasks.insert().values(time_block_id=block.id, task_id=task.id)
            )
        await _mirror_task_days(db, tasks, block.starts_at, tz)

    await db.refresh(block)
    logger.info("Slot created id=%s user=%s task_count=%d", block.id, user_id, len(task_ids))
    await _emit_day_effects(db, user_id, block, tasks=bool(task_ids))
    return block


async def _mirror_task_days(
    db: AsyncSession, tasks: list[Task], starts_at: datetime, tz: ZoneInfo
) -> None:
    """Move each *open* attached task onto the slot's local day (D-14).

    Linking is always allowed, but the implicit date mirror must never reopen a
    task the user already resolved: ``schedule_task`` moves a ``done``/``skipped``
    row back to ``scheduled`` and clears its ``completed_at``. Attaching a focus
    session to completed work therefore un-crossed it — editing the session in
    production on 2026-11-04 reopened "Order fish food dispenser" after the user
    had crossed it off, leaving an open copy beside the crossed-off one. A
    soft-deleted row is skipped for the same reason: the user removed it, and a
    slot edit must not schedule it back onto the board.
    """
    if not tasks:
        return
    day = to_local(starts_at, tz).date()
    for task in tasks:
        if task.deleted_at is not None or task.status in CLOSED_STATUSES:
            continue
        await schedule_task(db, task, scheduled_date=day, scheduled_time=None)


async def _replace_occurrence_tasks(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    task_ids: list[str],
    tz: ZoneInfo,
) -> list[Task]:
    """Replace one occurrence's attached tasks.

    Task links are the occurrence's content, not the series' metadata, so this
    is applied to the edited occurrence on every update path — the plain slot
    update and the recurrence-scope path both call it. Each *open* attached task
    is mirrored to the slot's local day (D-14).
    """
    await db.execute(time_block_tasks.delete().where(time_block_tasks.c.time_block_id == block.id))
    result = await db.execute(select(Task).where(Task.id.in_(task_ids), Task.user_id == user_id))
    tasks = list(result.scalars().all())
    for task in tasks:
        await db.execute(time_block_tasks.insert().values(time_block_id=block.id, task_id=task.id))
    await _mirror_task_days(db, tasks, block.starts_at, tz)
    return tasks


async def update_slot(db: AsyncSession, user_id: str, block: TimeBlock, data: dict) -> TimeBlock:
    """Update a slot's fields and/or task links (D-15)."""
    tz = await user_tz(db, user_id)
    # A running session's end belongs to Finish alone; a legacy client that
    # tries to close it through the generic slot update is told so instead of
    # leaving an in_progress row with a stamped end.
    ends_at_in_data = data.get("ends_at", _UNSET)
    if block.status == "in_progress" and ends_at_in_data not in (_UNSET, None):
        raise ValueError("Finish the focus session before changing its end time.")
    running_session = block.status == "in_progress"
    # Detach task links up front: they belong to the occurrence, so every path
    # below (including a scoped series edit) must apply them rather than let the
    # series operation silently discard them.
    task_ids: list[str] | None = data.pop("task_ids", None)
    recurrence_present = data.get("recurrence") is not None
    recurrence = data.pop("recurrence", None)
    scope = data.pop("scope", None)
    clear_recurrence = bool(data.pop("clear_recurrence", False))
    occurrence_date = _parse_optional_date(data.pop("occurrence_date", None))
    if recurrence_present or clear_recurrence or scope in ("this", "following", "all"):
        if data.get("ends_at", _UNSET) is None:
            raise ValueError("ends_at is required for slot updates")
        await _normalize_slot_datetimes(db, user_id, data)
        occurrence = occurrence_date or await _local_date(db, user_id, block)
        updated = await update_occurrence_with_scope(
            db,
            user_id,
            block,
            data=data,
            recurrence=recurrence if recurrence_present else None,
            scope=scope,
            clear_recurrence=clear_recurrence,
            occurrence_date=occurrence,
        )
        if task_ids is not None:
            await _replace_occurrence_tasks(db, user_id, updated, task_ids, tz)
            await db.flush()
            await db.refresh(updated)
        await _emit_day_effects(db, user_id, updated, tasks=task_ids is not None)
        return updated
    if data.get("ends_at", _UNSET) is None:
        raise ValueError("ends_at is required for slot updates")
    await _normalize_slot_datetimes(db, user_id, data)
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
        tasks = await _replace_occurrence_tasks(db, user_id, block, task_ids, tz)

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

        if running_session:
            # A running session's life area is its declared identity, not
            # something re-derived from whichever tasks are linked: the
            # incident's set spans work and personal, which the task derivation
            # would reject. An explicit area still wins.
            if requested_life_area is not None:
                block.life_area = requested_life_area
        else:
            block.life_area = await _resolve_slot_life_area(
                db,
                user_id,
                explicit_life_area=requested_life_area,
                tasks=tasks,
                goal_id=block.goal_id,
            )
    elif starts_at_changed:
        # starts_at day changed but task list unchanged — mirror new date to existing tasks.
        await _mirror_task_days(db, block.tasks, block.starts_at, tz)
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

    # Re-derive title if goal_id or task_ids changed (unless title was explicitly
    # set, or this is a running session — its title is the session's own). The
    # title is derived from the task list this write applied, never the stale
    # relationship: otherwise the rename lags one update behind.
    if (
        (requested_goal_id is not _UNSET or task_ids is not None)
        and not title_explicitly_set
        and not running_session
    ):
        linked_tasks = tasks if task_ids is not None else block.tasks
        block.title = await _derive_slot_title(
            db,
            user_id,
            title=None,
            block_type=block.block_type,
            effort_category=block.effort_category,
            tasks=linked_tasks,
            goal_id=block.goal_id,
        )

    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Slot updated id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, tasks=task_ids is not None)
    return block


async def restore_slot(db: AsyncSession, user_id: str, block: TimeBlock, data: dict) -> TimeBlock:
    """Put a slot back into a previously captured state.

    The inverse of a slot write. Restorable fields and ``task_ids`` are applied
    through ``update_slot`` so they run the same obligations as a forward write;
    ``status``, ``cancellation_reason`` and ``series_id`` are not updatable
    through ``update_slot`` and are applied directly, then the slot's reminders
    are resynced and its day/momentum staleness declared.
    """
    data = dict(data)
    status = data.pop("status", _UNSET)
    cancellation_reason = data.pop("cancellation_reason", _UNSET)
    series_id = data.pop("series_id", _UNSET)
    # ``update_slot`` rejects an explicit None ends_at (in-progress slots have
    # none), so restore that field directly after the field update.
    ends_at_override = _UNSET
    if data.get("ends_at", _UNSET) is None:
        ends_at_override = None
        data.pop("ends_at", None)
    # ``update_slot`` reads an offset-free datetime as user-local, but a
    # snapshot's naive datetime came from the database and is really UTC.
    for field in ("starts_at", "ends_at"):
        value = data.get(field)
        if isinstance(value, datetime) and value.tzinfo is None:
            data[field] = value.replace(tzinfo=UTC)

    if data:
        await update_slot(db, user_id, block, data)
    if ends_at_override is not _UNSET:
        block.ends_at = ends_at_override
    status_changed = status is not _UNSET and status != block.status
    left_running = status_changed and block.status == "in_progress"
    if status is not _UNSET:
        block.status = status
    if cancellation_reason is not _UNSET:
        block.cancellation_reason = cancellation_reason
    if series_id is not _UNSET:
        block.series_id = series_id
    await db.flush()
    await sync_slot_notifications(db, block)
    if left_running:
        await send_focus_window(db, user_id, block.id)
    await db.refresh(block)
    logger.info("Slot restored id=%s user=%s status=%s", block.id, user_id, block.status)
    await _emit_day_effects(db, user_id, block, momentum=status_changed)
    return block


async def cancel_slot(
    db: AsyncSession, user_id: str, block: TimeBlock, *, reason: str | None = None
) -> TimeBlock:
    """Soft-cancel a slot (D-11/D-16). Does NOT clear linked tasks' scheduled_date."""
    was_running = block.status == "in_progress"
    block.status = "cancelled"
    block.cancellation_reason = reason
    await db.flush()
    await sync_slot_notifications(db, block)
    if was_running:
        await send_focus_window(db, user_id, block.id)
    await db.refresh(block)
    logger.info("Slot cancelled id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, tasks=bool(block.tasks))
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
    await _emit_day_effects(db, user_id, block)
    return SnoozeResult(block=block, recommend_replan=block.snooze_count >= 3)


def _assert_planned(block: TimeBlock, target: str) -> None:
    if block.status != "planned":
        raise ValueError(
            f"Cannot mark a {block.status} block as {target}; only planned blocks can transition."
        )


async def uncomplete_slot(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Reopen a done slot, returning it to planned."""
    if block.status != "done":
        raise ValueError(f"Cannot reopen a {block.status} block; only done blocks can be reopened.")
    block.status = "planned"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Slot reopened id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def complete_slot(db: AsyncSession, user_id: str, block: TimeBlock) -> CompletionResult:
    """Mark a planned slot done and witness it with today's counts."""
    _assert_planned(block, "done")
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)

    day = await _local_date(db, user_id, block)
    slots = await list_slots_for_day(db, user_id, day)
    done_today = sum(1 for slot in slots if slot.status == "done")
    planned_today = len(slots)
    if done_today < planned_today:
        summary = f"That's {done_today} of {planned_today} today."
    else:
        summary = "Done — that counts."

    milestone = None
    if block.series_id is not None:
        shown_up = await db.scalar(
            select(func.count())
            .select_from(TimeBlock)
            .where(
                TimeBlock.user_id == user_id,
                TimeBlock.series_id == block.series_id,
                TimeBlock.status == "done",
            )
        )
        if shown_up in (10, 25):
            milestone = f"That's {shown_up} times you've shown up for this."

    logger.info("Slot completed id=%s user=%s done_today=%d", block.id, user_id, done_today)
    write_effect(EffectResource.day_plan, day.isoformat())
    write_effect(EffectResource.momentum, day.isoformat())
    return CompletionResult(
        slot=block,
        summary=summary,
        done_today=done_today,
        planned_today=planned_today,
        milestone=milestone,
    )


async def momentum(db: AsyncSession, user_id: str, day: date_type) -> MomentumOut:
    """Witness-first momentum: trailing 7 days and this week's series effort."""
    tz = await user_tz(db, user_id)
    window_start = day - timedelta(days=6)
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    through = max(day, await today(db, user_id) + timedelta(days=2), sunday)
    await ensure_series_materialized(db, user_id, through)

    start_utc, _ = await day_bounds(db, user_id, window_start)
    _, end_utc = await day_bounds(db, user_id, day)
    result = await db.execute(
        select(TimeBlock.starts_at).where(
            TimeBlock.user_id == user_id,
            TimeBlock.status == "done",
            TimeBlock.starts_at >= start_utc,
            TimeBlock.starts_at < end_utc,
        )
    )
    done_dates = {_as_utc(row[0]).astimezone(tz).date() for row in result.all()}
    days = []
    for offset in range(7):
        d = window_start + timedelta(days=offset)
        days.append(MomentumDayOut(date=d, showed_up=d in done_dates))
    days_shown_up = len(done_dates)

    week_start_utc, _ = await day_bounds(db, user_id, monday)
    _, week_end_utc = await day_bounds(db, user_id, sunday)
    result = await db.execute(
        select(TimeBlock).where(
            TimeBlock.user_id == user_id,
            TimeBlock.series_id.is_not(None),
            TimeBlock.status.in_(("planned", "done")),
            TimeBlock.starts_at >= week_start_utc,
            TimeBlock.starts_at < week_end_utc,
        )
    )
    rows = list(result.scalars().all())
    series_ids = {row.series_id for row in rows}
    series_by_id: dict[str, SlotSeries] = {}
    if series_ids:
        series_result = await db.execute(
            select(SlotSeries).where(SlotSeries.id.in_(series_ids), SlotSeries.user_id == user_id)
        )
        series_by_id = {series.id: series for series in series_result.scalars().all()}

    effort: dict[str, MomentumSeriesEffortOut] = {}
    for row in rows:
        series = series_by_id.get(row.series_id)
        if series is None:
            continue
        entry = effort.get(row.series_id)
        if entry is None:
            entry = MomentumSeriesEffortOut(
                series_id=series.id,
                title=series.title,
                cadence=cadence_label(series),
                done=0,
                planned=0,
            )
            effort[row.series_id] = entry
        entry.planned += 1
        if row.status == "done":
            entry.done += 1

    return MomentumOut(
        date=day,
        window_days=7,
        days_shown_up=days_shown_up,
        days=days,
        series_effort=list(effort.values()),
        quiet_week=days_shown_up <= 2,
    )


def assert_block_accepts_feedback(block: TimeBlock) -> None:
    if block.block_type not in _FEEDBACK_BLOCK_TYPES:
        raise ValueError(f"Feedback is only available on focus blocks, not {block.block_type}.")
    if block.status not in _FEEDBACK_STATUSES:
        raise ValueError(f"Feedback is no longer available on a {block.status} block.")


async def get_session_feedback(
    db: AsyncSession, user_id: str, block_id: str
) -> SessionFeedback | None:
    result = await db.execute(
        select(SessionFeedback)
        .join(TimeBlock, TimeBlock.id == SessionFeedback.time_block_id)
        .where(
            SessionFeedback.time_block_id == block_id,
            SessionFeedback.user_id == user_id,
            # A deleted slot's check-in goes with it (and comes back on Undo).
            TimeBlock.status != DELETED_STATUS,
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
    note: str | None = None,
) -> SessionFeedback:
    assert_block_accepts_feedback(block)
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
    logger.info("Session feedback created block=%s user=%s", block.id, user_id)
    return feedback


async def update_session_feedback(
    db: AsyncSession,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    focus_rating: int | None = None,
    work_rating: int | None = None,
    note: str | None,
) -> SessionFeedback:
    if focus_rating is not None:
        feedback.focus_rating = focus_rating
    if work_rating is not None:
        feedback.work_rating = work_rating
    if note is not None:
        feedback.note = note
    await db.flush()
    await db.refresh(feedback)
    return feedback


async def delete_session_feedback(db: AsyncSession, feedback: SessionFeedback) -> None:
    await db.delete(feedback)
    await db.flush()


async def restore_session(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    status: str,
    had_feedback: bool,
    feedback: dict,
) -> tuple[TimeBlock, SessionFeedback | None]:
    """Put a session's status and feedback back into a captured state.

    The inverse of ``planner.resolve_session``: it sets the status, restores or
    removes the feedback row, then runs the same obligations as the forward
    resolution — reminder resync and the day/momentum Effects.
    """
    block.status = status
    existing = await get_session_feedback(db, user_id, block.id)
    if had_feedback:
        if existing is None:
            existing = await create_session_feedback(db, user_id, block, **feedback)
        else:
            existing = await update_session_feedback(db, block, existing, **feedback)
    elif existing is not None:
        await delete_session_feedback(db, existing)
        existing = None
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Session restored id=%s user=%s status=%s", block.id, user_id, block.status)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block, existing


async def save_feedback_lesson(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    llm: LLMClient | None = None,
) -> str | None:
    """Save a lesson memory under Planning when the feedback note states one.

    The owner's note is the memory's quote and the feedback its ``source_ref``.
    No evidence is recorded (#552). Returns the memory id, or None when the note
    states no lesson.

    One feedback holds at most one lesson: an edited note rewrites the lesson it
    already produced, and a note that stops stating one forgets it.
    """
    if llm is None:
        llm = get_llm_client(model=settings.simple_model)

    extractor = FeedbackLessonExtractor(llm)
    block_ctx = {
        "title": block.title,
        "block_type": block.block_type,
        "effort_category": block.effort_category,
        "starts_at": block.starts_at.isoformat() if block.starts_at else None,
    }
    feedback_ctx = {
        "focus_rating": feedback.focus_rating,
        "work_rating": feedback.work_rating,
        "note": feedback.note,
    }
    draft = await extractor.extract(block_ctx, feedback_ctx)
    existing = (await active_by_source_refs(db, user_id, "session_feedback", [feedback.id])).get(
        feedback.id
    )
    if draft is None:
        if existing is not None:
            await forget_memory(db, existing)
            logger.info("Feedback lesson forgotten block=%s memory=%s", block.id, existing.id)
        return None

    quote = (feedback.note or "").strip()
    if existing is not None:
        updated = await update_memory(
            db, existing, {"text": draft.lesson.strip(), "source_quote": quote}
        )
        logger.info("Feedback lesson rewritten block=%s memory=%s", block.id, updated.id)
        return updated.id

    memory = await remember(
        db,
        user_id,
        {
            "text": draft.lesson.strip(),
            "domain": "planning",
            "kind": "lesson",
            "source": "user_stated",
            "source_quote": quote,
        },
        source_ref=("session_feedback", feedback.id),
    )
    logger.info("Feedback lesson saved block=%s memory=%s", block.id, memory.id)
    return memory.id
