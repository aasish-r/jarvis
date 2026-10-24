"""The day's items, read from the item itself (#182/#223).

There is no separate resolution record any more (ADR-0035). A day item's outcome
and reason live on the item the user acted on:

- a block's own ``status`` is the outcome (``done``) or its absence
  (``planned``); a cancelled block is a drop and its ``cancellation_reason`` is
  why;
- a task's own ``status`` is the outcome (``done``/``skipped``); a skipped task's
  reason is the latest ``skipped`` row in the task event log.

This module owns only reads: :func:`list_day_items`, :func:`unresolved_day_items`
and :func:`plan_vs_actual`. The write side lives in ``coaching/resolve.py`` and
applies through the owning planner/tasks service.

``coaching`` is a leaf: it may read planner/tasks through their services, and
nothing imports it back (design record §12 I1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.gcal.busy import BusyDayStatus
from app.domains.gcal.service import read_busy_for_day
from app.domains.planner import service as planner_service
from app.domains.planner.models import TimeBlock
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task

RefType = Literal["time_block", "task"]

REF_TYPES: tuple[str, ...] = ("time_block", "task")

#: Statuses a day item can read. There is no stored "missed" (ADR-0035): a
#: planned block whose end passed is derived *unanswered* by the client clock.
DAY_ITEM_STATUSES: tuple[str, ...] = ("planned", "done", "dropped", "open")

#: Only focus and task blocks are day-loop items; breaks and personal blocks are
#: the shape of the day, not work the user keeps or drops.
_DAY_BLOCK_TYPES = ("focus", "task")


@dataclass(frozen=True, slots=True)
class DayItem:
    """One thing the day asked of the user, with its own outcome and reason.

    ``status`` is the item's state in the day-loop vocabulary: ``planned`` (a
    block still open, including a running focus session), ``open`` (a task not
    done), ``done``, or ``dropped`` (a cancelled block or a skipped task).
    ``reason`` is the eight-value coaching reason when the item carries one; it
    is read from ``cancellation_reason`` or the task event log, never inferred.
    """

    ref_type: RefType
    ref_id: str
    title: str
    status: str
    minutes: int | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PlanVsActual:
    """Planned time versus calendar-busy time inside the plan.

    ``away_of_planned_label`` is the one line a surface may show ("away 22 of
    45"). "Away" means the cached calendar was busy during planned time; it is
    **not** "distracted", "focused", "productive" or any other attention claim.
    The label is empty-product safe because both numbers are arithmetic.
    """

    day: date
    planned_minutes: int
    away_minutes: int
    away_of_planned_label: str
    planned_items: int
    done_items: int
    unresolved_items: int


# --- reads -------------------------------------------------------------------


def _as_utc(value: datetime) -> datetime:
    """Treat a naive stored timestamp as UTC, as the rest of the schema does."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _block_minutes(block: TimeBlock) -> int:
    """A block's planned length in minutes; an open-ended block has none."""
    if block.ends_at is None:
        return 0
    return max(0, int((_as_utc(block.ends_at) - _as_utc(block.starts_at)).total_seconds() // 60))


def _block_item_status(block: TimeBlock) -> str:
    """Fold the planner's four states onto the day-loop vocabulary."""
    if block.status == "done":
        return "done"
    if block.status == "cancelled":
        return "dropped"
    # `planned` and `in_progress` are both still asking the user.
    return "planned"


def _task_item_status(task: Task) -> str:
    if task.status == "done" or task.completed_at is not None:
        return "done"
    if task.status == "skipped":
        return "dropped"
    return "open"


def _block_reason(block: TimeBlock) -> str | None:
    """A cancelled block's stated reason, as stored on the item."""
    if block.status != "cancelled" or not block.cancellation_reason:
        return None
    reason = block.cancellation_reason.strip()
    return reason or None


async def _scheduled_tasks(db: AsyncSession, user_id: str, day: date) -> list[Task]:
    """Tasks the user put on this day, soft-deleted rows removed.

    Skipped tasks are kept: they are the day's drops and the day review and day
    line must count them.
    """
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.scheduled_date == day,
            Task.deleted_at.is_(None),
        )
        .order_by(Task.scheduled_time.is_(None), Task.scheduled_time, Task.created_at)
    )
    return list(result.scalars().all())


async def _skip_reasons(db: AsyncSession, user_id: str, task_ids: list[str]) -> dict[str, str]:
    """The latest stored skip reason per task, as recorded on the event log.

    The task event log is the record: ``tasks.skip_task`` appends the reason, so
    reading the newest ``skipped`` row is reading the item's own write.
    """
    if not task_ids:
        return {}
    result = await db.execute(
        select(TaskEvent.task_id, TaskEvent.reason)
        .where(
            TaskEvent.user_id == user_id,
            TaskEvent.task_id.in_(task_ids),
            TaskEvent.to_status == "skipped",
            TaskEvent.reason.is_not(None),
        )
        .order_by(TaskEvent.created_at.desc(), TaskEvent.id.desc())
    )
    reasons: dict[str, str] = {}
    for task_id, reason in result.all():
        if task_id in reasons or not reason:
            continue
        value = reason.strip()
        if value:
            reasons[task_id] = value
    return reasons


async def list_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """Everything the user's local ``day`` asked of them, in plan order.

    Blocks come from the planner's own day read, widened to include cancelled
    rows so drops are visible; tasks come from their ``scheduled_date`` including
    skipped rows. Each item carries its own outcome and reason — nothing here
    writes.
    """
    items: list[DayItem] = []
    for block in await planner_service.list_slots_for_day(db, user_id, day, include_cancelled=True):
        if block.block_type not in _DAY_BLOCK_TYPES:
            continue
        items.append(
            DayItem(
                ref_type="time_block",
                ref_id=block.id,
                title=block.title,
                status=_block_item_status(block),
                minutes=_block_minutes(block),
                reason=_block_reason(block),
            )
        )
    tasks = await _scheduled_tasks(db, user_id, day)
    reasons = await _skip_reasons(db, user_id, [task.id for task in tasks])
    for task in tasks:
        items.append(
            DayItem(
                ref_type="task",
                ref_id=task.id,
                title=task.title,
                status=_task_item_status(task),
                minutes=task.estimated_minutes,
                reason=reasons.get(task.id),
            )
        )
    return items


def _is_resolved(item: DayItem) -> bool:
    return item.status in ("done", "dropped")


async def unresolved_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """The day's items still asking for a gesture — planned/open items only.

    ``GET /api/coaching/device/today`` returns exactly this list; the phone treats
    it as actionable.
    """
    return [item for item in await list_day_items(db, user_id, day) if not _is_resolved(item)]


async def day_item_for_ref(
    db: AsyncSession, user_id: str, ref_type: str, ref_id: str
) -> DayItem | None:
    """Read one item by ref, owner-scoped, with its final status and reason."""
    if ref_type == "time_block":
        block = await planner_service.get_slot(db, user_id, ref_id)
        if block is None:
            return None
        return DayItem(
            ref_type="time_block",
            ref_id=block.id,
            title=block.title,
            status=_block_item_status(block),
            minutes=_block_minutes(block),
            reason=_block_reason(block),
        )
    if ref_type == "task":
        task = await db.scalar(select(Task).where(Task.user_id == user_id, Task.id == ref_id))
        if task is None:
            return None
        reasons = await _skip_reasons(db, user_id, [task.id])
        return DayItem(
            ref_type="task",
            ref_id=task.id,
            title=task.title,
            status=_task_item_status(task),
            minutes=task.estimated_minutes,
            reason=reasons.get(task.id),
        )
    return None


# --- plan vs actual ----------------------------------------------------------


def _merge(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Union of possibly-overlapping intervals, so nothing is counted twice."""
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _overlap_minutes(
    blocks: list[tuple[datetime, datetime]], busy: list[tuple[datetime, datetime]]
) -> int:
    """Minutes both sets share, computed over merged (disjoint) spans."""
    total = 0
    for block_start, block_end in _merge(blocks):
        for busy_start, busy_end in _merge(busy):
            start = max(block_start, busy_start)
            end = min(block_end, busy_end)
            if end > start:
                total += int((end - start).total_seconds() // 60)
    return total


async def _away_minutes(db: AsyncSession, user_id: str, day: date, blocks: list[TimeBlock]) -> int:
    """Calendar-busy minutes inside the day's planned blocks.

    Only a fresh cache counts. A stale/unknown/disconnected calendar returns
    zero rather than an invented number: "the coach does not know" must never
    render as "you were free" or as "you were distracted".
    """
    calendar = await read_busy_for_day(db, user_id, day)
    if calendar.status is not BusyDayStatus.ok or not calendar.intervals:
        return 0
    planned = [
        (_as_utc(block.starts_at), _as_utc(block.ends_at))
        for block in blocks
        if block.ends_at is not None
    ]
    busy = [
        (_as_utc(interval.starts_at), _as_utc(interval.ends_at)) for interval in calendar.intervals
    ]
    return _overlap_minutes(planned, busy)


async def plan_vs_actual(db: AsyncSession, user_id: str, day: date) -> PlanVsActual:
    """Planned minutes and the minutes the calendar was busy inside them.

    ``away`` is **calendar busy time overlapping planned blocks**, not attention
    telemetry and not a claim that the user was distracted. Nothing in this read
    looks at focus ratings, app usage or how the user felt; those would be a
    different question with a different consent family.
    """
    items = await list_day_items(db, user_id, day)
    blocks = await planner_service.list_slots_for_day(db, user_id, day)
    planned_minutes = sum(_block_minutes(block) for block in blocks)
    away_minutes = await _away_minutes(db, user_id, day, blocks)
    done_items = sum(1 for item in items if item.status == "done")
    return PlanVsActual(
        day=day,
        planned_minutes=planned_minutes,
        away_minutes=away_minutes,
        away_of_planned_label=f"away {away_minutes} of {planned_minutes}",
        planned_items=len(items),
        done_items=done_items,
        unresolved_items=sum(1 for item in items if not _is_resolved(item)),
    )


__all__ = [
    "DAY_ITEM_STATUSES",
    "REF_TYPES",
    "DayItem",
    "PlanVsActual",
    "RefType",
    "day_item_for_ref",
    "list_day_items",
    "plan_vs_actual",
    "unresolved_day_items",
]
