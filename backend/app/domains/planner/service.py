"""Planner domain service — slot CRUD with task-date mirroring (D-10 through D-16)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from datetime import date as date_type

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.feedback_learning_extractor import FeedbackLearningExtractor, derive_polarity
from app.ai.llm import LLMClient, get_llm_client
from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds, to_local, today, user_tz
from app.domains.goals.models import Goal
from app.domains.learnings.service import create_evidence, create_learning
from app.domains.notifications.service import cancel_by_ref, schedule
from app.domains.planner.models import SessionFeedback, SlotSeries, TimeBlock, time_block_tasks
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
#: Minutes after ``ends_at`` before the end-of-slot check-in push (#209). The
#: grace keeps the ask out of the moment the block is still winding down.
CHECKIN_GRACE_MINUTES = 10
_AUTO_MISSABLE_TYPES = ("focus", "task")
#: The single automatic prompt (#209): one tap-to-resolve check-in per planned
#: focus/task block. ``focus_checkin`` is the pre-#209 kind Android routes to its
#: native check-in; ``task_checkin`` is new and Android falls back to Today.
_SLOT_NOTIFICATION_KINDS = ("slot_lead", "slot_start", "focus_checkin", "task_checkin")
# A focus session created from a duration and/or window: the maximum length and
# how far the end may sit past "now" and still count as already ended (clock skew
# between the client and the server, not a real future session).
MAX_FOCUS_SESSION_MINUTES = 24 * 60
_FOCUS_SESSION_END_TOLERANCE = timedelta(minutes=1)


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
    # `ends_at + grace`; the tap opens the resolution sheet (#209). `in_progress`
    # blocks never reach here (the Finish button owns that check-in), and
    # all-day blocks have no end, so they get no push.
    if block.block_type in ("focus", "task") and block.ends_at is not None:
        tz = await user_tz(db, block.user_id)
        start_local = to_local(block.starts_at, tz).strftime("%H:%M")
        end_local = to_local(block.ends_at, tz).strftime("%H:%M")
        kind = "focus_checkin" if block.block_type == "focus" else "task_checkin"
        reminders.append(
            (
                kind,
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
        select(TimeBlock)
        .options(selectinload(TimeBlock.series))
        .where(TimeBlock.id == slot_id, TimeBlock.user_id == user_id)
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


async def delete_slot(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    *,
    scope: str = "this",
    reason: str | None = None,
) -> TimeBlock:
    """Delete one occurrence, the rest of a series, or the whole series."""
    scope = scope if scope in ("this", "following", "all") else "this"
    if scope == "this":
        return await cancel_slot(db, user_id, block, reason=reason)
    if block.series_id is None:
        raise ValueError("This slot isn't part of a repeating series.")
    series = await _get_series(db, user_id, block.series_id)
    if series is None:
        return await cancel_slot(db, user_id, block, reason=reason)
    if scope == "all":
        await delete_series(db, user_id, series)
        # Series-wide deletes touch occurrences across days; declare the whole
        # day-plan namespace rather than guessing which days changed.
        write_effect(EffectResource.day_plan)
        return block
    occurrence_date = await _local_date(db, user_id, block)
    series.end_date = occurrence_date - timedelta(days=1)
    await db.flush()
    await _delete_future_planned_from(db, user_id, series, occurrence_date)
    logger.info("Slot series ended id=%s user=%s at=%s", series.id, user_id, occurrence_date)
    write_effect(EffectResource.day_plan)
    return block


async def list_slots_for_day(db: AsyncSession, user_id: str, day: date_type) -> list[TimeBlock]:
    """Return visible day slots whose starts_at falls within the user's local day."""
    start_local, end_local = await day_bounds(db, user_id, day)
    result = await db.execute(
        select(TimeBlock)
        .options(selectinload(TimeBlock.feedback), selectinload(TimeBlock.series))
        .where(
            TimeBlock.user_id == user_id,
            TimeBlock.starts_at >= start_local,
            TimeBlock.starts_at < end_local,
            TimeBlock.status.in_(["planned", "in_progress", "done", "missed"]),
        )
        .order_by(TimeBlock.starts_at)
    )
    return list(result.scalars().all())


async def list_due_tasks(db: AsyncSession, user_id: str) -> list[Task]:
    """Open tasks the Today tab lists as due, oldest due first (#141).

    Mirrors the planner's plannable-task query (``compute_day``): unscheduled
    confirmed/pending-review tasks plus anything whose due or scheduled date has
    reached the user's local today. Completed and soft-deleted rows are excluded.
    Kept in the planner domain so the device surface does not need the JWT-only
    tasks read path.
    """
    today_d = await today(db, user_id)
    stmt = (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.completed_at.is_(None),
            or_(
                (Task.scheduled_date.is_(None))
                & (Task.status.in_(["pending_review", "confirmed"])),
                Task.due_date <= today_d,
                Task.scheduled_date <= today_d,
            ),
        )
        .order_by(Task.priority.asc(), Task.due_date.asc().nulls_last())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def start_focus_session(db: AsyncSession, user_id: str) -> tuple[TimeBlock, bool]:
    """Start one focus session, or return the user's existing active session."""
    active = await db.scalar(
        select(TimeBlock).where(TimeBlock.user_id == user_id, TimeBlock.status == "in_progress")
    )
    if active is not None:
        await _emit_day_effects(db, user_id, active)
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
            await _emit_day_effects(db, user_id, active)
            return active, False
        raise
    await db.refresh(block)
    logger.info("Focus session started id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block)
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
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def create_focus_session(
    db: AsyncSession,
    user_id: str,
    data: dict,
    *,
    now: datetime | None = None,
) -> TimeBlock:
    """Create one focus session from a duration and/or a time window.

    ``data`` carries ``duration_minutes`` plus any of ``starts_at`` / ``ends_at``
    (offset-free values are read in the user's timezone). Missing pieces are
    derived: a duration with only ``starts_at`` ends later, a duration with only
    ``ends_at`` started earlier, and a bare duration starts now. A window that
    has already ended — "a 1 hour focus session ending now" — is recorded as
    ``done``; a window that ends later is planned. Everything else (title,
    tasks, goal, life area) goes through the ordinary slot create seam.
    """
    resolved_now = _as_utc(now) if now is not None else datetime.now(UTC)
    await _normalize_slot_datetimes(db, user_id, data)
    duration = data.pop("duration_minutes", None)
    starts_at: datetime | None = data.pop("starts_at", None)
    ends_at: datetime | None = data.pop("ends_at", None)

    if duration is None and starts_at is None and ends_at is None:
        raise ValueError("Give a duration, a start time, or an end time for the focus session.")
    if duration is not None and not 1 <= duration <= MAX_FOCUS_SESSION_MINUTES:
        raise ValueError("A focus session must be between 1 minute and 24 hours.")

    if starts_at is not None and ends_at is not None:
        if _as_utc(ends_at) <= _as_utc(starts_at):
            raise ValueError("A focus session must end after it starts.")
        actual = int((_as_utc(ends_at) - _as_utc(starts_at)).total_seconds() // 60)
        if duration is not None and abs(actual - duration) > 1:
            raise ValueError(
                f"That window is {actual} minutes, not the {duration} minutes given. "
                "Pass the times or the duration, and make them agree."
            )
    elif starts_at is not None:
        if duration is None:
            raise ValueError("Give a duration with the start time, or pass both times.")
        ends_at = _as_utc(starts_at) + timedelta(minutes=duration)
    elif ends_at is not None:
        if duration is None:
            raise ValueError("Give a duration with the end time, or pass both times.")
        starts_at = _as_utc(ends_at) - timedelta(minutes=duration)
    else:
        assert duration is not None
        starts_at = resolved_now
        ends_at = resolved_now + timedelta(minutes=duration)

    assert starts_at is not None and ends_at is not None
    already_ended = _as_utc(ends_at) <= resolved_now + _FOCUS_SESSION_END_TOLERANCE
    data["starts_at"] = starts_at
    data["ends_at"] = ends_at
    data["block_type"] = "focus"
    data.setdefault("source", "manual")
    if not (data.get("title") or "").strip():
        data["title"] = "Focus session"

    block = await create_slot(db, user_id, data)
    if already_ended:
        block.status = "done"
        await db.flush()
        await sync_slot_notifications(db, block)
        await db.refresh(block)
        logger.info("Focus session logged id=%s user=%s", block.id, user_id)
        await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def _normalize_slot_datetimes(db: AsyncSession, user_id: str, data: dict) -> None:
    """Treat offset-free planner inputs as times in the user's timezone."""
    tz = await user_tz(db, user_id)
    for field in ("starts_at", "ends_at"):
        value = data.get(field)
        if value is not None and value.tzinfo is None:
            data[field] = value.replace(tzinfo=tz).astimezone(UTC)


async def create_slot(db: AsyncSession, user_id: str, data: dict) -> TimeBlock:
    """Create a new time slot and mirror scheduled_date to linked tasks (D-14)."""
    await _normalize_slot_datetimes(db, user_id, data)
    recurrence = data.pop("recurrence", None)
    task_ids: list[str] = data.pop("task_ids", [])
    if recurrence and task_ids:
        raise ValueError("Recurring slots can't link tasks yet.")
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
            # Date mirror: task belongs to the slot's day (D-14).
            await schedule_task(
                db, task, scheduled_date=to_local(block.starts_at, tz).date(), scheduled_time=None
            )

    await db.refresh(block)
    logger.info("Slot created id=%s user=%s task_count=%d", block.id, user_id, len(task_ids))
    await _emit_day_effects(db, user_id, block, tasks=bool(task_ids))
    return block


async def update_slot(db: AsyncSession, user_id: str, block: TimeBlock, data: dict) -> TimeBlock:
    """Update a slot's fields and/or task links (D-15)."""
    tz = await user_tz(db, user_id)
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
        await _emit_day_effects(db, user_id, updated)
        return updated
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
                db, task, scheduled_date=to_local(block.starts_at, tz).date(), scheduled_time=None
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
                db, task, scheduled_date=to_local(block.starts_at, tz).date(), scheduled_time=None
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
    if status is not _UNSET:
        block.status = status
    if cancellation_reason is not _UNSET:
        block.cancellation_reason = cancellation_reason
    if series_id is not _UNSET:
        block.series_id = series_id
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Slot restored id=%s user=%s status=%s", block.id, user_id, block.status)
    await _emit_day_effects(db, user_id, block, momentum=status_changed)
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


async def mark_session_done(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    _assert_planned(block, "done")
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Session marked done id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def mark_missed_session_done(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    """Write the user's ``done`` over the auto-miss sweep's guess (#207).

    The sweep flips a forgotten block to ``missed``; when the user later says the
    work did happen, the record follows the user, not the guess. Only ``missed``
    is accepted here — ``mark_session_done`` still owns the planned transition,
    so no ordinary completion becomes a silent reopen.
    """
    if block.status != "missed":
        raise ValueError(
            f"Cannot mark a {block.status} block as done; only a missed block is reopened."
        )
    block.status = "done"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Missed session marked done id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


async def mark_session_missed(db: AsyncSession, user_id: str, block: TimeBlock) -> TimeBlock:
    _assert_planned(block, "missed")
    block.status = "missed"
    await db.flush()
    await sync_slot_notifications(db, block)
    await db.refresh(block)
    logger.info("Session marked missed id=%s user=%s", block.id, user_id)
    await _emit_day_effects(db, user_id, block, momentum=True)
    return block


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
            TimeBlock.status.in_(("planned", "done", "missed")),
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


async def extract_and_attach_learning(
    db: AsyncSession,
    user_id: str,
    block: TimeBlock,
    feedback: SessionFeedback,
    *,
    llm: LLMClient | None = None,
) -> str | None:
    if llm is None:
        llm = get_llm_client(model=settings.simple_model)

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
            "occurred_on": (
                to_local(block.starts_at, await user_tz(db, user_id)).date()
                if block.starts_at
                else await today(db, user_id)
            ),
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
