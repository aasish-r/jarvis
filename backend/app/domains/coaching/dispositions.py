"""The day loop (#182): what today's plan held, and how each item ended.

The auto-miss sweep already flips a forgotten block to ``missed``; that is
planner *state*, not a resolution. The day loop is the explicit negotiation on
top: every unfinished item gets ``done | moved | dropped`` **plus** one of the
eight reasons (§5.11), so a plan never carries over silently and "not done"
stops being the failure state — "unresolved" is.

This module owns three things:

- :func:`list_day_items` — the day's focus/task blocks, scheduled tasks and due
  commitments, each joined to its disposition when one exists.
- :func:`set_disposition` — validate, upsert one row, and apply the write that
  makes the disposition true through the owning domain's own service.
- :func:`plan_vs_actual` — planned minutes vs the minutes a cached calendar was
  busy **inside** those planned blocks. It reports time, never attention: a
  meeting during a focus block means the block was not available, which is a
  fact about the calendar, not about the user's concentration.

``coaching`` is a leaf: it may read and write planner/tasks through their
services, and nothing imports it back (design record §12 I1). That is also why
the day line is a coaching read rather than a field on ``planner.dayPlan``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import to_local, user_tz
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.models import Commitment
from app.domains.coaching.reasons import CommitmentReason
from app.domains.gcal.busy import BusyDayStatus
from app.domains.gcal.service import read_busy_for_day
from app.domains.planner import service as planner_service
from app.domains.planner.models import TimeBlock
from app.domains.tasks import service as tasks_service
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

RefType = Literal["time_block", "task", "commitment"]

REF_TYPES: tuple[str, ...] = ("time_block", "task", "commitment")
#: The three terminal outcomes the day loop offers. "Missed" is not one of them:
#: it is the planner's guess about a block, never a resolution (§12 I10).
DISPOSITION_STATUSES: tuple[str, ...] = ("done", "moved", "dropped")

#: Only focus and task blocks are day-loop items; breaks and personal blocks are
#: the shape of the day, not work the user dispositioned.
_DAY_BLOCK_TYPES = ("focus", "task")
#: Visible block states on a day. ``cancelled`` is gone from the plan entirely.
_PLANNED_BLOCK_STATUSES = ("planned", "in_progress", "done", "missed")
#: Task states that are already resolved by a deliberate act elsewhere.
_TASK_EXCLUDED_STATUSES = ("skipped",)
#: An item is resolved when its own state says so, or a disposition says so.
_RESOLVED_STATUSES = frozenset({"done", "kept"})


@dataclass(frozen=True, slots=True)
class DayItem:
    """One thing the day asked of the user, with its resolution if any.

    ``status`` is the item's own state (``planned``/``missed`` for a block,
    ``open`` for a task, ``open``/``kept`` for a commitment, ``done`` when the
    underlying record is done). ``disposition`` is the user's stated outcome and
    reason, which may exist even when the record still reads ``missed`` — the
    sweep's guess is never rewritten, the disposition is the truth of record.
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


async def _due_commitments(db: AsyncSession, user_id: str, day: date) -> list[Commitment]:
    """Promises due on this day. Moved/dropped ones are resolved and off the agenda."""
    result = await db.execute(
        select(Commitment)
        .where(
            Commitment.user_id == user_id,
            Commitment.due_at == day,
            Commitment.status.in_(("open", "kept")),
        )
        .order_by(Commitment.created_at)
    )
    return list(result.scalars().all())


async def _dispositions_by_ref(
    db: AsyncSession, user_id: str, refs: dict[str, set[str]]
) -> dict[tuple[str, str], CoachingDisposition]:
    """Load this user's dispositions for the given refs, keyed by identity."""
    clauses = [
        and_(CoachingDisposition.ref_type == ref_type, CoachingDisposition.ref_id.in_(ids))
        for ref_type, ids in refs.items()
        if ids
    ]
    if not clauses:
        return {}
    result = await db.execute(
        select(CoachingDisposition).where(CoachingDisposition.user_id == user_id, or_(*clauses))
    )
    return {(row.ref_type, row.ref_id): row for row in result.scalars().all()}


async def list_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """Everything the user's local ``day`` asked of them, in plan order.

    Blocks come from the planner's own day read (so the local-day boundary is
    the ADR-0008 clock's), tasks from their ``scheduled_date``, and commitments
    from their ``due_at``. Each is attached to its disposition if one exists;
    nothing here writes.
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
    for commitment in await _due_commitments(db, user_id, day):
        items.append(
            DayItem(
                ref_type="commitment",
                ref_id=commitment.id,
                title=commitment.what,
                status=commitment.status,
            )
        )

    refs: dict[str, set[str]] = {ref_type: set() for ref_type in REF_TYPES}
    for item in items:
        refs[item.ref_type].add(item.ref_id)
    dispositions = await _dispositions_by_ref(db, user_id, refs)
    return [
        replace(item, disposition=dispositions.get((item.ref_type, item.ref_id))) for item in items
    ]


def _is_resolved(item: DayItem) -> bool:
    if item.status in _RESOLVED_STATUSES:
        return True
    return item.disposition is not None and item.disposition.status in DISPOSITION_STATUSES


async def unresolved_day_items(db: AsyncSession, user_id: str, day: date) -> list[DayItem]:
    """The day's items with no done/moved/dropped outcome — the day loop's work.

    A block the sweep marked ``missed`` is unresolved until the user says what
    happened; so is a scheduled task still open and a promise still open.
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
        if item.status in ("done", "kept")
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


def _validate_reason(reason: str | CommitmentReason | None, status: str) -> str | None:
    """The reason for one outcome: required unless the outcome is ``done``.

    Ruling 1 makes ``kept`` the only reason-free outcome, so a completed item is
    one tap and a moved/dropped item must say why. Requiring a reason for
    ``done`` would make the honest one-tap confirmation impossible.
    """
    if reason is None or (isinstance(reason, str) and not reason.strip()):
        if status == "done":
            return None
        raise ValueError("A disposition needs one of the eight coaching reasons.")
    try:
        return CommitmentReason(reason).value
    except ValueError as exc:
        raise ValueError(f"Unknown coaching reason: {reason!r}") from exc


async def _load_ref(
    db: AsyncSession, user_id: str, ref_type: str, ref_id: str
) -> TimeBlock | Task | Commitment:
    """Load the referenced record, scoped to its owner, or fail loudly."""
    model: type[TimeBlock] | type[Task] | type[Commitment] = {
        "time_block": TimeBlock,
        "task": Task,
        "commitment": Commitment,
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
    ref: TimeBlock | Task | Commitment,
    day: date,
) -> None:
    """Reject a disposition aimed at a day the item does not belong to."""
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        tz = await user_tz(db, user_id)
        actual = to_local(ref.starts_at, tz).date()
    elif ref_type == "task":
        assert isinstance(ref, Task)
        actual = ref.scheduled_date
    else:
        assert isinstance(ref, Commitment)
        actual = ref.due_at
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


async def _apply_outcome(
    db: AsyncSession,
    user_id: str,
    *,
    ref_type: str,
    ref: TimeBlock | Task | Commitment,
    status: str,
    reason: str,
    note: str | None,
) -> None:
    """Make the stated outcome true through the owning domain's own service.

    The disposition record is the user's account; this is the state change that
    keeps the plan honest. Each leg is guarded by the record's current state, so
    re-applying a disposition (or resolving an already-resolved item) is a no-op
    rather than a second write.
    """
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        if status == "done":
            if ref.status == "planned":
                await planner_service.complete_slot(db, user_id, ref)
            elif ref.status == "in_progress" and ref.block_type == "focus":
                await planner_service.finish_focus_session(db, user_id, ref)
            # A `missed` block stays missed: the sweep's history is not rewritten.
        elif ref.status == "planned":
            await planner_service.cancel_slot(db, user_id, ref, reason=note or reason)
        if status == "done":
            await commitments_service.resolve_from_ref(db, user_id, ref_type="slot", ref_id=ref.id)
    elif ref_type == "task":
        assert isinstance(ref, Task)
        if status == "done":
            if ref.status != "done":
                await tasks_service.complete_task(db, ref)
            await commitments_service.resolve_from_ref(db, user_id, ref_type="task", ref_id=ref.id)
        # moved/dropped: tasks have no reason-bearing state of their own today, so
        # the disposition row is the record and the task is left as it stands.
    else:
        assert isinstance(ref, Commitment)
        if ref.status != "open":
            return
        if status == "done":
            await commitments_service.resolve_commitment(
                db, user_id, ref.id, status="kept", note=note
            )
        else:
            await commitments_service.resolve_commitment(
                db, user_id, ref.id, status=status, reason=reason, note=note
            )


async def set_disposition(
    db: AsyncSession,
    user_id: str,
    *,
    ref_type: RefType | str,
    ref_id: str,
    status: str,
    reason: str | CommitmentReason | None,
    note: str | None = None,
    day: date | None = None,
) -> CoachingDisposition:
    """Resolve one day item with an outcome and a reason; one row per item.

    ``day`` is optional: the capabilities resolve items by id from any day's
    review, while a surface that is showing a specific day passes it so an item
    from another day cannot be resolved by mistake. Writes declare the
    ``coaching`` effect and, when the day is known, ``dayPlan:<day>``.
    """
    if ref_type not in REF_TYPES:
        raise ValueError(f"Unknown disposition ref_type: {ref_type!r}")
    if status not in DISPOSITION_STATUSES:
        raise ValueError(f"Unknown disposition status: {status!r}")
    reason_value = _validate_reason(reason, status)

    ref = await _load_ref(db, user_id, ref_type, ref_id)
    if day is not None:
        await _assert_ref_on_day(db, user_id, ref_type, ref, day)

    existing = await _get_disposition(db, user_id, ref_type, ref_id)
    if (
        existing is not None
        and existing.status == status
        and existing.reason == reason_value
        and existing.note == note
    ):
        # Same outcome, same reason: the day loop is idempotent, not chatty.
        return existing

    resolved_at = datetime.now(UTC).replace(tzinfo=None)
    if existing is None:
        existing = CoachingDisposition(user_id=user_id, ref_type=ref_type, ref_id=ref_id)
        db.add(existing)
    existing.status = status
    existing.reason = reason_value
    existing.note = note
    existing.resolved_at = resolved_at
    await db.flush()

    await _apply_outcome(
        db,
        user_id,
        ref_type=ref_type,
        ref=ref,
        status=status,
        reason=reason_value,
        note=note,
    )

    write_effect(EffectResource.coaching)
    if day is not None:
        write_effect(EffectResource.day_plan, day.isoformat())
    logger.info(
        "Disposition set user=%s ref=%s/%s status=%s reason=%s",
        user_id,
        ref_type,
        ref_id,
        status,
        reason_value,
    )
    return existing


__all__ = [
    "DISPOSITION_STATUSES",
    "REF_TYPES",
    "DayItem",
    "PlanVsActual",
    "RefType",
    "list_day_items",
    "plan_vs_actual",
    "set_disposition",
    "unresolved_day_items",
]
