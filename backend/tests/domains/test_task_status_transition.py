"""T10 (#310): one status-transition rule across every write path.

Before this ticket the complete/skip/update seams each set ``completed_at``
themselves, and the schedule/defer/start/bulk paths could move a task back to an
open status while leaving the done stamp (or a Missed provenance mark) set. The
rule now lives in ``service.apply_status_transition``; these tests pin every
path that previously drifted, plus the bulk verbs' "open rows unless the filter
says otherwise" default.
"""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.tasks import (
    BulkCompleteInput,
    BulkDeferInput,
    BulkRescheduleInput,
    BulkUpdateInput,
    RestoreTasksBatchInput,
)
from app.domains.tasks.events_service import list_events_for_task
from app.domains.tasks.models import Task
from app.domains.tasks.service import (
    complete_task,
    complete_tasks,
    create_task,
    defer_task,
    defer_tasks,
    get_task,
    list_bulk_tasks,
    reschedule_tasks,
    restore_task,
    schedule_task,
    skip_task,
    start_task,
    update_task,
    update_tasks,
)


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _done_task(db, user, **fields) -> Task:
    fields.setdefault("title", "Done task")
    fields.setdefault("status", "done")
    fields.setdefault("completed_at", datetime.now(UTC))
    task = Task(user_id=user.id, **fields)
    db.add(task)
    await db.flush()
    return task


async def _missed_task(db, user, **fields) -> Task:
    fields.setdefault("title", "Missed task")
    fields.setdefault("status", "skipped")
    fields.setdefault("scheduled_date", date.today() - timedelta(days=3))
    fields.setdefault("auto_skipped_at", datetime.now(UTC))
    task = Task(user_id=user.id, **fields)
    db.add(task)
    await db.flush()
    return task


# --- The rule, through every single-task path --------------------------------


async def test_completing_stamps_and_leaving_done_clears_the_stamp(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Write", "status": "confirmed"})

    await complete_task(db, task)
    assert task.status == "done"
    assert task.completed_at is not None

    await skip_task(db, task)
    assert task.status == "skipped"
    assert task.completed_at is None


async def test_update_reopen_clears_the_completion_stamp(db, sample_user):
    task = await _done_task(db, sample_user)

    await update_task(db, task, {"status": "confirmed"})

    assert (task.status, task.completed_at) == ("confirmed", None)
    [event] = await list_events_for_task(db, task.id)
    assert (event.from_status, event.to_status) == ("done", "confirmed")


async def test_update_reopen_clears_a_missed_provenance(db, sample_user):
    task = await _missed_task(db, sample_user)

    await update_task(db, task, {"status": "confirmed"})

    assert task.auto_skipped_at is None
    assert task.missed is False


async def test_a_late_completion_clears_the_missed_mark(db, sample_user):
    task = await _missed_task(db, sample_user)

    await update_task(db, task, {"status": "done"})

    assert task.status == "done"
    assert task.completed_at is not None
    assert task.auto_skipped_at is None
    # The historical auto-skip event stays in the row's history.
    events = await list_events_for_task(db, task.id)
    assert events == [] or events[-1].to_status == "done"


async def test_schedule_reopens_without_the_stamp(db, sample_user):
    task = await _done_task(db, sample_user)

    await schedule_task(db, task, date.today() + timedelta(days=1))

    assert (task.status, task.completed_at) == ("scheduled", None)


async def test_defer_reopens_without_the_stamp(db, sample_user):
    task = await _done_task(db, sample_user)

    await defer_task(db, task)

    assert (task.status, task.completed_at) == ("confirmed", None)
    assert task.deferred_count == 1


async def test_start_reopens_without_the_stamp(db, sample_user):
    task = await _done_task(db, sample_user)

    await start_task(db, task)

    assert (task.status, task.completed_at) == ("in_progress", None)


async def test_reopening_a_missed_row_clears_the_provenance(db, sample_user):
    task = await _missed_task(db, sample_user)

    await start_task(db, task)

    assert (task.status, task.completed_at, task.auto_skipped_at) == (
        "in_progress",
        None,
        None,
    )


async def test_restore_writes_the_snapshots_stamps_not_new_ones(db, sample_user):
    task = await _done_task(db, sample_user)
    previous_completion = task.completed_at.replace(tzinfo=None)

    await restore_task(db, task, {"status": "confirmed", "completed_at": None})

    assert (task.status, task.completed_at) == ("confirmed", None)
    [event] = await list_events_for_task(db, task.id)
    assert (event.from_status, event.to_status) == ("done", "confirmed")

    # Restoring the completion back keeps its captured instant rather than
    # stamping a new one.
    await restore_task(db, task, {"status": "done", "completed_at": previous_completion})
    assert task.completed_at == previous_completion


# --- The bulk verbs reuse the same rule --------------------------------------


async def test_bulk_complete_and_reschedule_reuse_the_rule(db, sample_user):
    done = await _done_task(db, sample_user, title="Already done")
    open_task = await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})

    await complete_tasks(db, [open_task])
    assert (open_task.status, open_task.completed_at is not None) == ("done", True)

    await reschedule_tasks(db, [done], date.today() + timedelta(days=2))
    assert done.status == "scheduled"
    assert done.completed_at is None


async def test_bulk_update_and_defer_reuse_the_rule(db, sample_user):
    done = await _done_task(db, sample_user, title="Done then updated")
    awaited = await _done_task(db, sample_user, title="Done then deferred")

    await update_tasks(db, [done], {"priority": 1, "status": "confirmed"})
    assert (done.status, done.completed_at) == ("confirmed", None)

    await defer_tasks(db, [awaited], new_date=date.today() + timedelta(days=1))
    assert (awaited.status, awaited.completed_at) == ("scheduled", None)


# --- Bulk verbs default to open rows ----------------------------------------


async def test_list_bulk_tasks_defaults_to_open_rows(db, sample_user):
    done = await _done_task(db, sample_user, title="Done")
    open_task = await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})

    matched = await list_bulk_tasks(db, sample_user.id)

    assert [task.id for task in matched] == [open_task.id]
    assert done.id != open_task.id


async def test_an_explicit_status_filter_still_wins(db, sample_user):
    done = await _done_task(db, sample_user, title="Done")
    await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})

    from app.domains.tasks.schemas import TaskFilter

    matched = await list_bulk_tasks(db, sample_user.id, TaskFilter(status="done"))
    assert [task.id for task in matched] == [done.id]


async def test_bulk_complete_skips_resolved_rows_unless_named(db, sample_user):
    done = await _done_task(db, sample_user, title="Done", status="skipped", completed_at=None)
    open_task = await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})

    capability = build_default_registry().get("tasks.bulk_complete")
    result = await capability.run(
        _context(db, sample_user), BulkCompleteInput(ids=[done.id, open_task.id])
    )

    assert result.output["matched"] == 1
    assert result.output["task_ids"] == [open_task.id]
    assert done.status == "skipped"
    assert open_task.status == "done"


async def test_bulk_reschedule_defaults_to_open_rows(db, sample_user):
    done = await _done_task(db, sample_user)
    open_task = await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})
    target = date.today() + timedelta(days=3)

    capability = build_default_registry().get("tasks.bulk_reschedule")
    result = await capability.run(
        _context(db, sample_user),
        BulkRescheduleInput(ids=[done.id, open_task.id], scheduled_date=target),
    )

    assert result.output["matched"] == 1
    assert done.status == "done" and done.completed_at is not None
    assert (open_task.status, open_task.scheduled_date) == ("scheduled", target)


async def test_bulk_defer_and_update_default_to_open_rows(db, sample_user):
    done = await _done_task(db, sample_user)
    open_task = await create_task(db, sample_user.id, {"title": "Open", "status": "confirmed"})

    registry = build_default_registry()
    deferred = await registry.get("tasks.bulk_defer").run(
        _context(db, sample_user), BulkDeferInput(ids=[done.id, open_task.id])
    )
    assert deferred.output["matched"] == 1
    assert done.status == "done"

    updated = await registry.get("tasks.bulk_update").run(
        _context(db, sample_user), BulkUpdateInput(ids=[done.id, open_task.id], set_priority=1)
    )
    assert updated.output["matched"] == 1
    assert (await get_task(db, sample_user.id, done.id)).priority == 3
    assert (await get_task(db, sample_user.id, open_task.id)).priority == 1


# --- Undo restores the stamps a reopen cleared -------------------------------


async def test_undoing_a_bulk_reschedule_restores_the_stamp(db, sample_user):
    done = await _done_task(db, sample_user)
    previous = done.completed_at.replace(tzinfo=None)

    registry = build_default_registry()
    result = await registry.get("tasks.bulk_reschedule").run(
        _context(db, sample_user),
        BulkRescheduleInput(
            ids=[done.id],
            status="done",
            scheduled_date=date.today() + timedelta(days=4),
        ),
    )
    assert done.completed_at is None

    await registry.get("tasks.restore_batch").run(
        _context(db, sample_user),
        RestoreTasksBatchInput(tasks=result.undo.params["tasks"]),
    )

    restored = await get_task(db, sample_user.id, done.id)
    assert restored.completed_at == previous
    assert restored.status == "done"


async def test_a_skipped_row_with_a_stale_stamp_is_never_missed_after_reopen(db, sample_user):
    """The derived Missed flag follows the one rule, not the old broken path."""
    task = await _missed_task(db, sample_user)
    task.scheduled_date = date.today() + timedelta(days=1)
    await update_task(db, task, {"status": "scheduled"})

    assert task.missed is False
    assert (await db.execute(select(Task).where(Task.id == task.id))).scalar_one() is task


# --- Plan-change events survive an unchanged status -------------------------
#
# The transition log is also the plan-change history the coaching day read
# consumes: a reschedule or defer keeps the row's status (`scheduled`), so the
# event must still be written or "moved from the 5th to the 9th" disappears.


async def test_rescheduling_an_already_scheduled_row_logs_the_plan_change(db, sample_user):
    task = await create_task(
        db,
        sample_user.id,
        {"title": "Write", "status": "scheduled", "scheduled_date": date.today()},
    )

    await schedule_task(db, task, date.today() + timedelta(days=3))

    events = await list_events_for_task(db, task.id)
    assert [(event.from_status, event.to_status) for event in events] == [
        ("scheduled", "scheduled")
    ]


async def test_deferring_an_already_scheduled_row_keeps_its_original_date(db, sample_user):
    original = date.today()
    task = await create_task(
        db,
        sample_user.id,
        {"title": "Write", "status": "scheduled", "scheduled_date": original},
    )

    await defer_task(db, task, new_date=date.today() + timedelta(days=2), reason="busy")

    [event] = await list_events_for_task(db, task.id)
    assert (event.from_status, event.to_status) == ("scheduled", "scheduled")
    assert event.reason == "busy"
    assert event.metadata_json == {"original_date": original.isoformat()}
