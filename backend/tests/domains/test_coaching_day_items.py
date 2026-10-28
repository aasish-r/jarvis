"""The day's items (#182/#223): outcomes and reasons read from the item itself.

There is no disposition record any more (ADR-0035). A block's status is the
outcome and its ``cancellation_reason`` is the reason; a task's status is the
outcome and its ``skipped`` event row is the reason. These tests pin the reads
(day review items, unresolved items, plan-vs-actual) and the one resolver, with
owner scoping, day assertion and reason validation.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.effects import current_effects, drain_effects
from app.domains.coaching import resolve as resolve_service
from app.domains.coaching.day_items import (
    day_item_for_ref,
    list_day_items,
    plan_vs_actual,
    unresolved_day_items,
)
from app.domains.gcal.models import GCalBusyDay, GCalBusyInterval, GCalConnection
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import list_slots_for_day
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.events_service import list_events_for_task
from app.domains.tasks.models import Task
from app.domains.tasks.service import skip_task

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)
YESTERDAY = TODAY - timedelta(days=1)


# --- helpers -----------------------------------------------------------------


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def _block(
    user_id: str,
    *,
    day: date = TODAY,
    hour: int = 9,
    minutes: int = 45,
    status: str = "planned",
    block_type: str = "focus",
    title: str = "Deep work",
    reason: str | None = None,
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title=title,
        block_type=block_type,
        source="manual",
        starts_at=start.astimezone(UTC),
        ends_at=(start + timedelta(minutes=minutes)).astimezone(UTC),
        status=status,
        cancellation_reason=reason,
    )


def _task(
    user_id: str,
    *,
    day: date | None = TODAY,
    status: str = "confirmed",
    title: str = "Write the report",
    estimated_minutes: int | None = 30,
) -> Task:
    return Task(
        user_id=user_id,
        title=title,
        status=status,
        scheduled_date=day,
        estimated_minutes=estimated_minutes,
    )


async def _seed_calendar(
    db,
    user_id: str,
    busy: dict[date, list[tuple[datetime, datetime]]],
    *,
    connected: bool = True,
) -> None:
    """Write a fresh calendar cache (or nothing at all) for some local days."""
    if not connected:
        return
    stamp = datetime.now(UTC).replace(tzinfo=None)
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    for local_date, intervals in busy.items():
        db.add(
            GCalBusyDay(
                user_id=user_id,
                local_date=local_date,
                timezone=str(IST),
                busy_seconds=sum(int((end - start).total_seconds()) for start, end in intervals),
                event_count=len(intervals),
                synced_at=stamp,
            )
        )
        for index, (start, end) in enumerate(intervals):
            db.add(
                GCalBusyInterval(
                    user_id=user_id,
                    local_date=local_date,
                    starts_at=start.astimezone(UTC),
                    ends_at=end.astimezone(UTC),
                    all_day=False,
                    source_calendar_id="primary",
                    source_event_id=f"evt-{local_date.isoformat()}-{index}",
                )
            )
    await db.flush()


# --- the day's items ---------------------------------------------------------


async def test_list_day_items_collects_blocks_and_tasks(db, sample_user):
    block = _block(sample_user.id)
    task = _task(sample_user.id)
    # Noise that must not be part of today's loop.
    other_day = _block(sample_user.id, day=TODAY + timedelta(days=1), title="Tomorrow")
    deleted = _task(sample_user.id, title="Deleted")
    deleted.deleted_at = datetime.now(UTC).replace(tzinfo=None)
    meeting_block = _block(sample_user.id, block_type="meeting", title="Lunch")
    db.add_all([block, task, other_day, deleted, meeting_block])
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    ids = {(item.ref_type, item.ref_id) for item in items}
    assert ("time_block", block.id) in ids
    assert ("task", task.id) in ids
    assert not {other_day.id, deleted.id, meeting_block.id} & {item.ref_id for item in items}
    by_id = {item.ref_id: item for item in items}
    assert by_id[block.id].status == "planned"
    assert by_id[block.id].minutes == 45
    assert by_id[task.id].status == "open"
    assert by_id[task.id].minutes == 30


async def test_a_dropped_block_carries_its_own_reason(db, sample_user):
    block = _block(sample_user.id, status="cancelled", reason="no-longer-matters", title="Dropped")
    db.add(block)
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)

    item = next(row for row in items if row.ref_id == block.id)
    assert item.status == "dropped"
    assert item.reason == "no-longer-matters"


async def test_a_skipped_task_carries_the_reason_from_its_event_log(db, sample_user):
    task = _task(sample_user.id, status="skipped")
    db.add(task)
    await db.flush()
    await skip_task(db, task, reason="context-changed")

    items = await list_day_items(db, sample_user.id, TODAY)

    item = next(row for row in items if row.ref_id == task.id)
    assert item.status == "dropped"
    assert item.reason == "context-changed"
    assert [event.to_status for event in await list_events_for_task(db, task.id)] == ["skipped"]


async def test_a_planned_or_done_item_has_no_reason(db, sample_user):
    planned = _block(sample_user.id, hour=9)
    done = _block(sample_user.id, hour=11, status="done")
    done_task = _task(sample_user.id, title="Done task", status="done")
    db.add_all([planned, done, done_task])
    await db.flush()

    items = await list_day_items(db, sample_user.id, TODAY)
    reasons = {item.ref_id: item.reason for item in items}

    assert reasons[planned.id] is None
    assert reasons[done.id] is None
    assert reasons[done_task.id] is None


# --- the unresolved set ------------------------------------------------------


async def test_unresolved_excludes_done_and_dropped_items(db, sample_user):
    planned = _block(sample_user.id, hour=9, title="Still planned")
    done_block = _block(sample_user.id, hour=10, status="done", title="Done block")
    dropped_block = _block(
        sample_user.id, hour=11, status="cancelled", reason="capacity", title="Dropped block"
    )
    open_task = _task(sample_user.id, title="Still open")
    done_task = _task(sample_user.id, status="done", title="Already done")
    skipped_task = _task(sample_user.id, status="skipped", title="Already skipped")
    db.add_all([planned, done_block, dropped_block, open_task, done_task, skipped_task])
    await db.flush()

    unresolved = await unresolved_day_items(db, sample_user.id, TODAY)

    assert {item.ref_id for item in unresolved} == {planned.id, open_task.id}


# --- plan vs actual ----------------------------------------------------------


async def test_plan_vs_actual_is_plain_arithmetic(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, hour=9, minutes=45),
            _block(sample_user.id, hour=11, minutes=30),
            _task(sample_user.id),
        ]
    )
    await db.flush()

    plan = await plan_vs_actual(db, sample_user.id, TODAY)

    assert plan.planned_minutes == 75
    assert plan.away_minutes == 0
    assert plan.away_of_planned_label == "away 0 of 75"
    assert plan.planned_items == 3
    assert plan.done_items == 0
    assert plan.unresolved_items == 3


async def test_plan_vs_actual_counts_done_and_open(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, hour=9, status="done"),
            _block(sample_user.id, hour=11, status="cancelled", reason="capacity"),
            _task(sample_user.id, status="done"),
        ]
    )
    await db.flush()

    plan = await plan_vs_actual(db, sample_user.id, TODAY)

    # The cancelled block is still one of the day's items (a drop), not plan time.
    assert plan.planned_items == 3
    assert plan.done_items == 2
    assert plan.unresolved_items == 0


async def test_plan_vs_actual_reports_calendar_away_time(db, sample_user):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await db.flush()
    await _seed_calendar(
        db,
        sample_user.id,
        {TODAY: [(_local(TODAY, 9, 10), _local(TODAY, 9, 25))]},
    )

    plan = await plan_vs_actual(db, sample_user.id, TODAY)

    assert plan.planned_minutes == 45
    assert plan.away_minutes == 15
    assert plan.away_of_planned_label == "away 15 of 45"


async def test_plan_vs_actual_with_a_stale_calendar_invents_nothing(db, sample_user, monkeypatch):
    db.add(_block(sample_user.id, hour=9, minutes=45))
    await db.flush()

    async def _stale(*args, **kwargs):
        from app.domains.gcal.busy import BusyDay, BusyDayStatus

        return BusyDay(local_date=TODAY, status=BusyDayStatus.stale)

    import app.domains.coaching.day_items as day_items_module

    monkeypatch.setattr(day_items_module, "read_busy_for_day", _stale)

    plan = await plan_vs_actual(db, sample_user.id, TODAY)

    assert plan.away_minutes == 0
    assert plan.planned_minutes == 45


# --- the resolver ------------------------------------------------------------


async def test_resolving_done_completes_a_planned_block(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    drain_effects()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="done"
    )

    assert block.status == "done"
    assert resolved.item.status == "done"
    assert resolved.item.reason is None
    assert "coaching" in current_effects()
    assert f"dayPlan:{TODAY.isoformat()}" in current_effects()
    drain_effects()


async def test_resolving_done_completes_a_task(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="task", ref_id=task.id, outcome="done"
    )

    assert task.status == "done"
    assert task.completed_at is not None
    assert resolved.item.status == "done"


async def test_resolving_dropped_cancels_a_block_and_stores_the_reason(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        outcome="dropped",
        reason="no-longer-matters",
    )

    assert block.status == "cancelled"
    assert block.cancellation_reason == "no-longer-matters"
    assert resolved.item.status == "dropped"
    assert resolved.item.reason == "no-longer-matters"


async def test_dropping_needs_no_reason(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="dropped"
    )

    assert block.status == "cancelled"
    assert block.cancellation_reason is None
    assert resolved.item.reason is None


async def test_resolving_dropped_skips_a_task_with_its_reason(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="task", ref_id=task.id, outcome="dropped", reason="capacity"
    )

    assert task.status == "skipped"
    events = await db.execute(select(TaskEvent).where(TaskEvent.task_id == task.id))
    event = events.scalar_one()
    assert event.to_status == "skipped"
    assert event.reason == "capacity"
    assert resolved.item.status == "dropped"
    assert resolved.item.reason == "capacity"


async def test_resolving_done_finishes_a_running_focus_session(db, sample_user):
    block = _block(sample_user.id, status="in_progress")
    block.ends_at = None
    db.add(block)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="done"
    )

    assert block.status == "done"
    assert block.ends_at is not None
    assert resolved.item.status == "done"


async def test_the_resolver_infers_the_ref_type_from_the_id(db, sample_user):
    task = _task(sample_user.id)
    db.add(task)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_id=task.id, outcome="done"
    )

    assert resolved.item.ref_type == "task"
    assert task.status == "done"


async def test_repeating_the_same_outcome_is_a_no_op(db, sample_user):
    block = _block(sample_user.id, status="cancelled", reason="capacity")
    db.add(block)
    await db.flush()

    resolved = await resolve_service.resolve_item(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="dropped"
    )

    assert block.status == "cancelled"
    assert resolved.item.reason == "capacity"


async def test_an_unknown_reason_is_rejected(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown coaching reason"):
        await resolve_service.resolve_item(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            outcome="dropped",
            reason="too-ambitious",
        )
    assert block.status == "planned"


async def test_an_unknown_outcome_is_rejected(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="Unknown resolve outcome"):
        await resolve_service.resolve_item(
            db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="moved"
        )


async def test_a_cancelled_block_cannot_be_completed(db, sample_user):
    block = _block(sample_user.id, status="cancelled", reason="capacity")
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="can no longer be completed"):
        await resolve_service.resolve_item(
            db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="done"
        )


async def test_a_done_block_cannot_be_dropped(db, sample_user):
    block = _block(sample_user.id, status="done")
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="can no longer be dropped"):
        await resolve_service.resolve_item(
            db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="dropped"
        )


async def test_the_resolver_is_owner_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    block = _block(other.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not found"):
        await resolve_service.resolve_item(
            db, sample_user.id, ref_type="time_block", ref_id=block.id, outcome="done"
        )
    await db.refresh(block)
    assert block.status == "planned"


async def test_the_resolver_must_match_the_day_it_is_given(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not on"):
        await resolve_service.resolve_item(
            db,
            sample_user.id,
            ref_type="time_block",
            ref_id=block.id,
            outcome="done",
            day=YESTERDAY,
        )


async def test_an_unknown_ref_is_a_clear_error(db, sample_user):
    with pytest.raises(ValueError, match="No block or task"):
        await resolve_service.resolve_item(
            db, sample_user.id, ref_id="does-not-exist", outcome="done"
        )


async def test_day_item_for_ref_reads_the_final_state(db, sample_user):
    task = _task(sample_user.id, status="skipped")
    db.add(task)
    await db.flush()
    await skip_task(db, task, reason="avoidance")

    item = await day_item_for_ref(db, sample_user.id, "task", task.id)

    assert item is not None
    assert item.status == "dropped"
    assert item.reason == "avoidance"


async def test_a_cancelled_block_stays_on_the_planner_day_but_not_the_visible_list(
    db,
    sample_user,
):
    """The planner grid keeps cancelled blocks out; the day review widens the read."""
    block = _block(sample_user.id, status="cancelled", reason="capacity")
    db.add(block)
    await db.flush()

    assert await list_slots_for_day(db, sample_user.id, TODAY) == []
    assert [item.ref_id for item in await list_day_items(db, sample_user.id, TODAY)] == [block.id]
