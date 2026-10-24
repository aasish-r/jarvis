"""The day loop (#182): what today's plan held, and how each item ended.

An ended day item is resolved by the gesture that ends it: a tick writes
``done`` and a cancel writes ``dropped``. There is no machine guess and no
separate resolution workflow — the auto-miss sweep is retired, so no automated
path writes ``missed`` any more (an explicit session check-in answer on the
Android/assistant path may still record one). The day loop is the record on top:
every unfinished item gets ``done | moved | dropped`` with an optional reason
(§5.11), so a plan never carries over silently and "not done" stops being the
failure state — "unresolved" is.

This module owns three things:

- :func:`list_day_items` — the day's focus/task blocks and scheduled tasks,
  each joined to its disposition when one exists.
- :func:`set_disposition` — validate, upsert one row, and apply the write that
  makes the disposition true through the owning domain's own service.
- :func:`plan_vs_actual` — planned minutes vs the minutes a cached calendar was
  busy **inside** those planned blocks. It reports time, never attention: a
  meeting during a focus block means the block was not available, which is a
  fact about the calendar, not about the user's concentration.

``coaching`` is a leaf: it may read and write planner/tasks through their
services, and nothing imports it back (design record §12 I1). That is also why
the day line is a coaching read rather than a field on the planner's day read.

#207 makes a move real: ``moved`` carries a destination and reschedules through
the owning domain, and a disposition is scoped to the user-local day it belongs
to. That is the "moment of truth" loop — the destination day sees an ordinary
plan item, not a carried-over ghost. A legacy ``missed`` row can still be
written back to ``done`` when the user's tick says so.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import to_local, user_tz
from app.core.time import today as user_today
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.reasons import Reason
from app.domains.gcal.busy import BusyDayStatus
from app.domains.gcal.service import read_busy_for_day
from app.domains.notifications.service import cancel_by_ref
from app.domains.planner import service as planner_service
from app.domains.planner.models import TimeBlock
from app.domains.tasks import service as tasks_service
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

RefType = Literal["time_block", "task"]

REF_TYPES: tuple[str, ...] = ("time_block", "task")

#: Recurrence scopes a moved recurring block accepts.
MOVE_SCOPES: tuple[str, ...] = ("this", "following", "all")

#: Recurrence scopes a dropped recurring block accepts. A drop carries its own
#: scope so the cancel gesture can end one occurrence, this-and-following, or
#: the whole series in the one write that records the outcome.
DROP_SCOPES: tuple[str, ...] = ("this", "following", "all")

#: Check-in pushes cleared when an item is resolved. ``task_checkin`` lands with
#: #209; cancelling a kind nobody schedules yet is a harmless no-op, and keeping
#: the pair here means that sender needs no change to this module.
CHECKIN_NOTIFICATION_KINDS: tuple[str, ...] = ("focus_checkin", "task_checkin")
#: The three terminal outcomes the day loop offers. "Missed" is not one of them:
#: it is only a legacy planner state, never a resolution (§12 I10).
DISPOSITION_STATUSES: tuple[str, ...] = ("done", "moved", "dropped")

#: Only focus and task blocks are day-loop items; breaks and personal blocks are
#: the shape of the day, not work the user dispositioned.
_DAY_BLOCK_TYPES = ("focus", "task")
#: Visible block states on a day. ``cancelled`` is gone from the plan entirely.
_PLANNED_BLOCK_STATUSES = ("planned", "in_progress", "done", "missed")
#: Task states that are already resolved by a deliberate act elsewhere.
_TASK_EXCLUDED_STATUSES = ("skipped",)
#: An item is resolved when its own state says so, or a disposition says so.
_RESOLVED_STATUSES = frozenset({"done"})


@dataclass(frozen=True, slots=True)
class DayItem:
    """One thing the day asked of the user, with its resolution if any.

    ``status`` is the item's own state (``planned``/legacy ``missed`` for a
    block, ``open`` for a task, ``done`` when the underlying record is done).
    ``disposition`` is the user's stated outcome and reason, which may exist even
    when the record still reads a legacy ``missed`` — the disposition is the
    truth of record.
    """

    ref_type: RefType
    ref_id: str
    title: str
    status: str
    disposition: CoachingDisposition | None = None
    minutes: int | None = None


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


def _block_item_status(status: str) -> str:
    """Fold the planner's five states onto the day-loop vocabulary."""
    if status == "done":
        return "done"
    if status == "missed":
        return "missed"
    # `planned` and `in_progress` are both "not yet resolved".
    return "planned"


def _task_item_status(task: Task) -> str:
    return "done" if task.status == "done" or task.completed_at is not None else "open"


async def _scheduled_tasks(db: AsyncSession, user_id: str, day: date) -> list[Task]:
    """Tasks the user put on this day, soft-deleted and deliberately skipped removed."""
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.scheduled_date == day,
            Task.deleted_at.is_(None),
            Task.status.not_in(_TASK_EXCLUDED_STATUSES),
        )
        .order_by(Task.scheduled_time.is_(None), Task.scheduled_time, Task.created_at)
    )
    return list(result.scalars().all())


async def _dispositions_by_ref(
    db: AsyncSession, user_id: str, day: date, refs: dict[str, set[str]]
) -> dict[tuple[str, str], CoachingDisposition]:
    """Load this user's dispositions for the given refs **on this day**.

    Day-scoping is the whole point (#207): a block moved from Monday to Tuesday
    keeps Monday's disposition, so it does not resolve Tuesday's plan item. The
    destination day has to ask again.
    """
    clauses = [
        and_(CoachingDisposition.ref_type == ref_type, CoachingDisposition.ref_id.in_(ids))
        for ref_type, ids in refs.items()
        if ids
    ]
    if not clauses:
        return {}
    result = await db.execute(
        select(CoachingDisposition).where(
            CoachingDisposition.user_id == user_id,
            CoachingDisposition.resolution_day == day,
            or_(*clauses),
        )
    )
    return {(row.ref_type, row.ref_id): row for row in result.scalars().all()}


async def list_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """Everything the user's local ``day`` asked of them, in plan order.

    Blocks come from the planner's own day read (so the local-day boundary is
    the ADR-0008 clock's) and tasks from their ``scheduled_date``. Each is
    attached to its disposition when one exists **for this day**; nothing here
    writes.
    """
    items: list[DayItem] = []
    for block in await planner_service.list_slots_for_day(db, user_id, day):
        if block.block_type not in _DAY_BLOCK_TYPES:
            continue
        items.append(
            DayItem(
                ref_type="time_block",
                ref_id=block.id,
                title=block.title,
                status=_block_item_status(block.status),
                minutes=_block_minutes(block),
            )
        )
    for task in await _scheduled_tasks(db, user_id, day):
        items.append(
            DayItem(
                ref_type="task",
                ref_id=task.id,
                title=task.title,
                status=_task_item_status(task),
                minutes=task.estimated_minutes,
            )
        )
    refs: dict[str, set[str]] = {ref_type: set() for ref_type in REF_TYPES}
    for item in items:
        refs[item.ref_type].add(item.ref_id)
    dispositions = await _dispositions_by_ref(db, user_id, day, refs)
    return [
        replace(item, disposition=dispositions.get((item.ref_type, item.ref_id))) for item in items
    ]


def _is_resolved(item: DayItem) -> bool:
    if item.status in _RESOLVED_STATUSES:
        return True
    return item.disposition is not None and item.disposition.status in DISPOSITION_STATUSES


async def unresolved_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """The day's items with no done/moved/dropped outcome — the day loop's work.

    A legacy ``missed`` block is unresolved until the user says what happened
    (tick it done or cancel it dropped); so is a scheduled task still open.
    """
    return [item for item in await list_day_items(db, user_id, day) if not _is_resolved(item)]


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
    blocks = [
        block
        for block in await planner_service.list_slots_for_day(db, user_id, day)
        if block.status in _PLANNED_BLOCK_STATUSES
    ]
    planned_minutes = sum(_block_minutes(block) for block in blocks)
    away_minutes = await _away_minutes(db, user_id, day, blocks)
    done_items = sum(
        1
        for item in items
        if item.status == "done"
        or (item.disposition is not None and item.disposition.status == "done")
    )
    return PlanVsActual(
        day=day,
        planned_minutes=planned_minutes,
        away_minutes=away_minutes,
        away_of_planned_label=f"away {away_minutes} of {planned_minutes}",
        planned_items=len(items),
        done_items=done_items,
        unresolved_items=sum(1 for item in items if not _is_resolved(item)),
    )


# --- writes ------------------------------------------------------------------

Destination = dict[str, Any]


def _validate_reason(reason: str | Reason | None, status: str) -> str | None:
    """The optional reason for one outcome (#207/#223).

    Every outcome accepts no reason: ``done`` is one tap, ``moved`` is a
    destination, and ``dropped`` is the gesture itself — pressing a reason on
    every ending would make the honest path slower than the dishonest one. When
    a reason *is* given it must be one of the closed eight (§5.11), whichever
    outcome carries it.
    """
    if reason is None or (isinstance(reason, str) and not reason.strip()):
        return None
    try:
        return Reason(reason).value
    except ValueError as exc:
        raise ValueError(f"Unknown coaching reason: {reason!r}") from exc


def _validate_scope(scope: str | None, status: str) -> str:
    """Recurrence scope for a drop (``this | following | all``, default ``this``).

    Scope belongs to the cancel/drop gesture only. Sending it for ``done`` or
    ``moved`` is a caller mistake, not something to silently ignore: a move
    carries its scope on its destination instead.
    """
    if scope is None:
        return "this"
    if status != "dropped":
        raise ValueError("A disposition scope only applies when dropping an item.")
    if scope not in DROP_SCOPES:
        raise ValueError("A drop scope must be 'this', 'following' or 'all'.")
    return scope


async def infer_ref_type(db: AsyncSession, user_id: str, ref_id: str) -> str:
    """Name the item's own type when the caller only sent an id.

    The web knows its context, but the phone sends the item it
    was handed, so the item itself is the authority. A block and a task share no
    ids, so the first owner-scoped match wins.
    """
    for ref_type, model in (("time_block", TimeBlock), ("task", Task)):
        found = await db.scalar(
            select(model.id).where(model.user_id == user_id, model.id == ref_id)
        )
        if found is not None:
            return ref_type
    raise ValueError(f"No block or task '{ref_id}' was found.")


async def _load_ref(db: AsyncSession, user_id: str, ref_type: str, ref_id: str) -> TimeBlock | Task:
    """Load the referenced record, scoped to its owner, or fail loudly."""
    model: type[TimeBlock] | type[Task] = {
        "time_block": TimeBlock,
        "task": Task,
    }[ref_type]
    record = (
        await db.execute(select(model).where(model.user_id == user_id, model.id == ref_id))
    ).scalar_one_or_none()
    if record is None:
        raise ValueError(f"{ref_type} '{ref_id}' was not found.")
    return record


async def _assert_ref_on_day(
    db: AsyncSession,
    user_id: str,
    ref_type: str,
    ref: TimeBlock | Task,
    day: date,
) -> None:
    """Reject a disposition aimed at a day the item does not belong to."""
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        tz = await user_tz(db, user_id)
        actual = to_local(ref.starts_at, tz).date()
    else:
        assert isinstance(ref, Task)
        actual = ref.scheduled_date
    if actual != day:
        raise ValueError(f"That {ref_type} is not on {day.isoformat()}.")


async def _get_disposition(
    db: AsyncSession, user_id: str, ref_type: str, ref_id: str
) -> CoachingDisposition | None:
    result = await db.execute(
        select(CoachingDisposition).where(
            CoachingDisposition.user_id == user_id,
            CoachingDisposition.ref_type == ref_type,
            CoachingDisposition.ref_id == ref_id,
        )
    )
    return result.scalar_one_or_none()


# --- the destination ---------------------------------------------------------


def _destination_datetime(value: Any, field: str) -> datetime:
    """Read a destination instant; an offset-free value is local wall clock."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"A moved block's {field} must be an ISO datetime.") from exc
    raise ValueError(f"A moved block needs a {field}.")


def _destination_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("A moved task's scheduled_date must be YYYY-MM-DD.") from exc
    raise ValueError("A moved task needs a scheduled_date, or backlog=true.")


def _destination_time(value: Any) -> time | None:
    if value is None:
        return None
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    if isinstance(value, str) and value.strip():
        try:
            return time.fromisoformat(value.strip()).replace(second=0, microsecond=0)
        except ValueError as exc:
            raise ValueError("A moved task's scheduled_time must be HH:MM.") from exc
    raise ValueError("A moved task's scheduled_time must be HH:MM or null.")


def _local_wall(value: datetime, tz: ZoneInfo) -> datetime:
    """The same convention as ``SlotUpdateRequest``: naive input is local time."""
    if value.tzinfo is None:
        return value.replace(tzinfo=tz)
    return value.astimezone(tz)


def _wall_iso(value: datetime) -> str:
    """Offset-free local wall-clock ISO, the shape stored in ``destination``."""
    return value.replace(tzinfo=None).isoformat(timespec="seconds")


async def _prepare_destination(
    db: AsyncSession,
    user_id: str,
    ref_type: str,
    destination: Destination | None,
    status: str,
) -> Destination | None:
    """Validate the destination and return its storable form.

    A destination only belongs to a move. For a block it carries the local
    wall-clock start/end and the recurrence scope; for a task it carries the
    scheduled date/time or the backlog flag. Validation failures are
    ``ValueError`` and therefore HTTP 400 at every surface.
    """
    if destination is None:
        return None
    if status != "moved":
        raise ValueError("Only a moved item takes a destination.")

    if ref_type == "time_block":
        tz = await user_tz(db, user_id)
        start = _local_wall(_destination_datetime(destination.get("starts_at"), "starts_at"), tz)
        end = _local_wall(_destination_datetime(destination.get("ends_at"), "ends_at"), tz)
        if end <= start:
            raise ValueError("A moved block must end after it starts.")
        scope = destination.get("scope")
        if scope is not None and scope not in MOVE_SCOPES:
            raise ValueError("A move scope must be 'this', 'following' or 'all'.")
        return {
            "ref_type": "time_block",
            "starts_at": _wall_iso(start),
            "ends_at": _wall_iso(end),
            "scope": scope,
        }

    if bool(destination.get("backlog")):
        return {"ref_type": "task", "scheduled_date": None, "scheduled_time": None, "backlog": True}
    scheduled_day = _destination_date(destination.get("scheduled_date"))
    scheduled_time = _destination_time(destination.get("scheduled_time"))
    return {
        "ref_type": "task",
        "scheduled_date": scheduled_day.isoformat(),
        "scheduled_time": scheduled_time.strftime("%H:%M") if scheduled_time else None,
        "backlog": False,
    }


# --- applying the outcome through the owning domain --------------------------


async def _reopen_if_guessed(db: AsyncSession, user_id: str, block: TimeBlock) -> None:
    """A moved block is plan again, not a legacy ``missed`` row.

    The planner's series paths delete/re-materialize *planned* occurrences, so a
    missed block has to become planned before the move is routed; otherwise a
    scope edit would leave a stale missed row beside the new occurrence.
    """
    if block.status not in ("missed", "cancelled"):
        return
    block.status = "planned"
    block.cancellation_reason = None
    await db.flush()
    await planner_service.sync_slot_notifications(db, block)


async def _move_block(
    db: AsyncSession, user_id: str, block: TimeBlock, destination: Destination
) -> None:
    """Reschedule a block through the planner's existing local-day discipline."""
    tz = await user_tz(db, user_id)
    start = _local_wall(_destination_datetime(destination.get("starts_at"), "starts_at"), tz)
    end = _local_wall(_destination_datetime(destination.get("ends_at"), "ends_at"), tz)
    scope = destination.get("scope")
    occurrence_date = to_local(block.starts_at, tz).date()
    await _reopen_if_guessed(db, user_id, block)

    data = {"starts_at": start.astimezone(UTC), "ends_at": end.astimezone(UTC)}
    if block.series_id is None:
        if scope in ("following", "all"):
            raise ValueError("This slot isn't part of a repeating series.")
        updated = await planner_service.update_slot(db, user_id, block, data)
    else:
        updated = await planner_service.update_occurrence_with_scope(
            db,
            user_id,
            block,
            data=data,
            recurrence=None,
            scope=scope or "this",
            clear_recurrence=False,
            occurrence_date=occurrence_date,
        )
    write_effect(EffectResource.day_plan, to_local(updated.starts_at, tz).date().isoformat())


async def _move_task(db: AsyncSession, task: Task, destination: Destination) -> None:
    """Schedule the task on its destination day, or return it to the backlog."""
    if bool(destination.get("backlog")):
        await tasks_service.defer_task(db, task, new_date=None)
        return
    scheduled_day = _destination_date(destination.get("scheduled_date"))
    scheduled_time = _destination_time(destination.get("scheduled_time"))
    await tasks_service.schedule_task(db, task, scheduled_day, scheduled_time)
    write_effect(EffectResource.day_plan, scheduled_day.isoformat())


async def _cancel_checkins(db: AsyncSession, user_id: str, ref_id: str) -> None:
    """Clear a pending end-of-item check-in once the item is resolved (#209)."""
    for kind in CHECKIN_NOTIFICATION_KINDS:
        await cancel_by_ref(db, user_id, kind, ref_id)


async def _apply_outcome(
    db: AsyncSession,
    user_id: str,
    *,
    ref_type: str,
    ref: TimeBlock | Task,
    status: str,
    reason: str | None,
    note: str | None,
    destination: Destination | None,
    scope: str = "this",
) -> None:
    """Make the stated outcome true through the owning domain's own service.

    The disposition record is the user's account; this is the state change that
    keeps the plan honest. Each leg is guarded by the record's current state, so
    re-applying a disposition (or resolving an already-resolved item) is a no-op
    rather than a second write. ``scope`` is the drop's recurrence scope; it is
    validated by the caller and ignored by the done/moved legs.
    """
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        if status == "done":
            if ref.status == "planned":
                await planner_service.complete_slot(db, user_id, ref)
            elif ref.status == "in_progress" and ref.block_type == "focus":
                await planner_service.finish_focus_session(db, user_id, ref)
            elif ref.status == "missed":
                # The user's answer beats the legacy row state (#207).
                await planner_service.mark_missed_session_done(db, user_id, ref)
        elif status == "dropped":
            if ref.status != "cancelled":
                # The cancel gesture is the record: the planner's scoped delete
                # ends one occurrence, the rest of the series, or the whole
                # series (#223). A legacy `missed` row is ended the same way.
                await planner_service.delete_slot(
                    db, user_id, ref, scope=scope, reason=note or reason
                )
        elif destination is None:
            # Android's check-back path still sends `moved` with nowhere to go.
            logger.warning(
                "Deprecated moved disposition without a destination user=%s ref=time_block/%s; "
                "the item is recorded but not rescheduled.",
                user_id,
                ref.id,
            )
        else:
            await _move_block(db, user_id, ref, destination)
    else:
        assert isinstance(ref, Task)
        if status == "done":
            if ref.status != "done":
                await tasks_service.complete_task(db, ref)
        elif status == "dropped":
            if ref.status != "skipped":
                await tasks_service.skip_task(db, ref, reason=note or reason)
        elif destination is None:
            logger.warning(
                "Deprecated moved disposition without a destination user=%s ref=task/%s; "
                "the item is recorded but not rescheduled.",
                user_id,
                ref.id,
            )
        else:
            await _move_task(db, ref, destination)
    await _cancel_checkins(db, user_id, ref.id)


async def _resolution_day_for(
    db: AsyncSession, user_id: str, ref_type: str, ref: TimeBlock | Task, day: date | None
) -> date:
    """The day the outcome belongs to, resolved **before** a move is applied.

    A caller that names the day wins. Otherwise the item's own local day is the
    day the outcome belongs to: for a task that is its ``scheduled_date``; for a
    block it is the local date of its start. A task with no scheduled date (a
    backlog item resolved by id) falls back to the user's today.
    """
    if day is not None:
        return day
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        return to_local(ref.starts_at, await user_tz(db, user_id)).date()
    assert isinstance(ref, Task)
    if ref.scheduled_date is not None:
        return ref.scheduled_date
    return await user_today(db, user_id)


def _same_outcome(
    existing: CoachingDisposition,
    *,
    status: str,
    reason: str | None,
    note: str | None,
    destination: Destination | None,
) -> bool:
    """Whether re-asking would change nothing (the loop is idempotent)."""
    return (
        existing.status == status
        and existing.reason == reason
        and existing.note == note
        and existing.destination == destination
    )


async def set_disposition(
    db: AsyncSession,
    user_id: str,
    *,
    ref_type: RefType | str | None = None,
    ref_id: str,
    status: str,
    reason: str | Reason | None,
    note: str | None = None,
    day: date | None = None,
    destination: Destination | None = None,
    scope: str | None = None,
) -> CoachingDisposition:
    """Resolve one day item with an outcome and an optional reason; one row per item.

    ``day`` is optional: the capabilities resolve items by id from any day's
    review, while a surface that is showing a specific day passes it so an item
    from another day cannot be resolved by mistake. ``ref_type`` may be omitted
    when the item's own type is enough to tell (the web knows it; the phone
    sends only the id).

    ``scope`` is the recurrence scope of a **drop** only (``this | following |
    all``, default ``this``); the cancel popover sends it so one gesture can end
    an occurrence, this-and-following, or the whole series. Sending it with
    ``done`` or ``moved`` is a ``ValueError``, never ignored.

    A ``moved`` item that carries a ``destination`` is rescheduled through the
    planner or tasks service; one without a destination is the deprecated
    Android shape and is recorded without rescheduling. Writes declare the
    ``coaching`` effect and ``dayPlan:<resolution_day>`` — the resolution's own
    day, even when the caller did not pass one.
    """
    if ref_type is None:
        ref_type = await infer_ref_type(db, user_id, ref_id)
    if ref_type not in REF_TYPES:
        raise ValueError(f"Unknown disposition ref_type: {ref_type!r}")
    if status not in DISPOSITION_STATUSES:
        raise ValueError(f"Unknown disposition status: {status!r}")
    reason_value = _validate_reason(reason, status)
    scope_value = _validate_scope(scope, status)
    destination_value = await _prepare_destination(db, user_id, ref_type, destination, status)

    ref = await _load_ref(db, user_id, ref_type, ref_id)
    existing = await _get_disposition(db, user_id, ref_type, ref_id)
    if existing is not None and _same_outcome(
        existing,
        status=status,
        reason=reason_value,
        note=note,
        destination=destination_value,
    ):
        # Same outcome, same reason, same place: not chatty, not a second write.
        return existing

    # A move takes the item off the day it was on, so a follow-up edit on that
    # same resolution day is still legitimate; any other day must match.
    already_this_day = existing is not None and day is not None and existing.resolution_day == day
    if day is not None and not already_this_day:
        await _assert_ref_on_day(db, user_id, ref_type, ref, day)

    resolution_day = await _resolution_day_for(db, user_id, ref_type, ref, day)

    resolved_at = datetime.now(UTC).replace(tzinfo=None)
    if existing is None:
        existing = CoachingDisposition(user_id=user_id, ref_type=ref_type, ref_id=ref_id)
        db.add(existing)
    existing.status = status
    existing.reason = reason_value
    existing.note = note
    existing.resolved_at = resolved_at
    existing.resolution_day = resolution_day
    existing.destination = destination_value
    await db.flush()

    await _apply_outcome(
        db,
        user_id,
        ref_type=ref_type,
        ref=ref,
        status=status,
        reason=reason_value,
        note=note,
        destination=destination_value,
        scope=scope_value,
    )

    write_effect(EffectResource.coaching)
    write_effect(EffectResource.day_plan, resolution_day.isoformat())
    logger.info(
        "Disposition set user=%s ref=%s/%s status=%s reason=%s day=%s",
        user_id,
        ref_type,
        ref_id,
        status,
        reason_value,
        resolution_day.isoformat(),
    )
    return existing


__all__ = [
    "CHECKIN_NOTIFICATION_KINDS",
    "DISPOSITION_STATUSES",
    "DROP_SCOPES",
    "MOVE_SCOPES",
    "REF_TYPES",
    "DayItem",
    "PlanVsActual",
    "RefType",
    "infer_ref_type",
    "list_day_items",
    "plan_vs_actual",
    "set_disposition",
    "unresolved_day_items",
]
