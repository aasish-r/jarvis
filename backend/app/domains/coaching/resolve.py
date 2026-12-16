"""The one resolver for clients that need one (#223, ADR-0035).

``POST /api/coaching/resolve`` lets the Android cards and the Assistant say what
happened to one day item without a disposition record: the outcome and reason are
written onto the item itself, through the owning domain's own service. The web's
own surfaces use the block's gestures (tick/cancel) instead.

The resolver stores nothing of its own. It validates the ref belongs to the user
(and to ``day`` when given), applies ``done``/``dropped`` through the planner or
tasks service, and reads the final item back.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.time import to_local, user_tz
from app.core.time import today as user_today
from app.domains.coaching.day_items import DayItem, day_item_for_ref
from app.domains.coaching.reasons import Reason
from app.domains.planner import service as planner_service
from app.domains.planner.models import DELETED_STATUS, TimeBlock
from app.domains.tasks import service as tasks_service
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)

ResolveOutcome = Literal["done", "dropped"]
RefType = Literal["time_block", "task"]

OUTCOMES: tuple[str, ...] = ("done", "dropped")
REF_TYPES: tuple[str, ...] = ("time_block", "task")


@dataclass(frozen=True, slots=True)
class ResolvedItem:
    """The item just resolved, with the final status/reason read back."""

    item: DayItem
    day: date


def validate_reason(reason: str | Reason | None) -> str | None:
    """The optional reason: when given it must be one of the closed eight."""
    if reason is None:
        return None
    if isinstance(reason, Reason):
        return reason.value
    value = reason.strip()
    if not value:
        return None
    try:
        return Reason(value).value
    except ValueError as exc:
        raise ValueError(f"Unknown coaching reason: {reason!r}") from exc


async def _infer_ref_type(db: AsyncSession, user_id: str, ref_id: str) -> str:
    """Name the item's own type when the caller only sent an id."""
    for ref_type, model in (("time_block", TimeBlock), ("task", Task)):
        query = select(model.id).where(model.user_id == user_id, model.id == ref_id)
        if model is TimeBlock:
            # A deleted slot never happened, so there is nothing to resolve.
            query = query.where(TimeBlock.status != DELETED_STATUS)
        found = await db.scalar(query)
        if found is not None:
            return ref_type
    raise ValueError(f"No block or task '{ref_id}' was found.")


async def _load_ref(db: AsyncSession, user_id: str, ref_type: str, ref_id: str) -> TimeBlock | Task:
    """Load the referenced record, scoped to its owner, or fail loudly."""
    model: type[TimeBlock] | type[Task] = {
        "time_block": TimeBlock,
        "task": Task,
    }[ref_type]
    query = select(model).where(model.user_id == user_id, model.id == ref_id)
    if model is TimeBlock:
        query = query.where(TimeBlock.status != DELETED_STATUS)
    record = (await db.execute(query)).scalar_one_or_none()
    if record is None:
        raise ValueError(f"{ref_type} '{ref_id}' was not found.")
    return record


async def _assert_ref_on_day(
    db: AsyncSession, user_id: str, ref_type: str, ref: TimeBlock | Task, day: date
) -> None:
    """Reject a resolution aimed at a day the item does not belong to."""
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        tz = await user_tz(db, user_id)
        actual = to_local(ref.starts_at, tz).date()
    else:
        assert isinstance(ref, Task)
        actual = ref.scheduled_date
    if actual != day:
        raise ValueError(f"That {ref_type} is not on {day.isoformat()}.")


def _item_day(ref_type: str, ref: TimeBlock | Task, tz) -> date | None:
    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        return to_local(ref.starts_at, tz).date()
    assert isinstance(ref, Task)
    return ref.scheduled_date


async def _apply_block(
    db: AsyncSession, user_id: str, block: TimeBlock, outcome: str, reason: str | None
) -> None:
    """Apply one gesture to a block through the planner's own services."""
    if outcome == "done":
        if block.status == "planned":
            await planner_service.complete_slot(db, user_id, block)
        elif block.status == "in_progress" and block.block_type == "focus":
            await planner_service.finish_focus_session(db, user_id, block)
        elif block.status == "done":
            return  # already the stated outcome
        else:
            raise ValueError(f"That block is {block.status} and can no longer be completed.")
        return
    if block.status in ("planned", "in_progress"):
        await planner_service.cancel_slot(db, user_id, block, reason=reason)
    elif block.status == "cancelled":
        return  # already the stated outcome
    else:
        raise ValueError(f"That block is {block.status} and can no longer be dropped.")


async def _apply_task(
    db: AsyncSession, user_id: str, task: Task, outcome: str, reason: str | None
) -> None:
    """Apply one gesture to a task through the tasks domain's own services."""
    if outcome == "done":
        if task.status == "done" or task.completed_at is not None:
            return
        await tasks_service.complete_task(db, task)
        return
    if task.status == "skipped":
        return
    if task.status == "done" or task.completed_at is not None:
        raise ValueError("That task is done and can no longer be dropped.")
    await tasks_service.skip_task(db, task, reason=reason)


async def resolve_item(
    db: AsyncSession,
    user_id: str,
    *,
    ref_type: str | None = None,
    ref_id: str,
    outcome: str,
    reason: str | Reason | None = None,
    day: date | None = None,
) -> ResolvedItem:
    """Resolve one day item and return it with its final status and reason.

    ``day`` is optional: a surface showing a specific day passes it so an item
    from another day cannot be resolved by mistake. ``ref_type`` may be omitted
    when the item's own type is enough to tell. Writes declare ``coaching`` and
    ``dayPlan:<the item's local day>``, the same Effects a day read honours.
    """
    if outcome not in OUTCOMES:
        raise ValueError(f"Unknown resolve outcome: {outcome!r}")
    reason_value = validate_reason(reason)
    if ref_type is None:
        ref_type = await _infer_ref_type(db, user_id, ref_id)
    if ref_type not in REF_TYPES:
        raise ValueError(f"Unknown resolve ref_type: {ref_type!r}")

    ref = await _load_ref(db, user_id, ref_type, ref_id)
    if day is not None:
        await _assert_ref_on_day(db, user_id, ref_type, ref, day)
    tz = await user_tz(db, user_id)
    item_day = _item_day(ref_type, ref, tz) or day or await user_today(db, user_id)

    if ref_type == "time_block":
        assert isinstance(ref, TimeBlock)
        await _apply_block(db, user_id, ref, outcome, reason_value)
    else:
        assert isinstance(ref, Task)
        await _apply_task(db, user_id, ref, outcome, reason_value)

    write_effect(EffectResource.coaching)
    write_effect(EffectResource.day_plan, item_day.isoformat())
    logger.info(
        "Day item resolved user=%s ref=%s/%s outcome=%s reason=%s",
        user_id,
        ref_type,
        ref_id,
        outcome,
        reason_value,
    )
    item = await day_item_for_ref(db, user_id, ref_type, ref_id)
    if item is None:  # pragma: no cover - the record was loaded above
        raise ValueError(f"{ref_type} '{ref_id}' was not found.")
    return ResolvedItem(item=item, day=item_day)


__all__ = [
    "OUTCOMES",
    "REF_TYPES",
    "RefType",
    "ResolveOutcome",
    "ResolvedItem",
    "resolve_item",
    "validate_reason",
]
