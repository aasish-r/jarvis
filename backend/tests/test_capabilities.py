"""Seam 2: the Capability contract.

Each Capability's `run` is exercised against the real test database, asserting
the domain effect (or the View Reference it surfaces). These are wiring tests —
the underlying domain services already have their own suites.
"""

from datetime import date, time, timedelta

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    PermissionScope,
    ViewReference,
)
from app.ai.capabilities.task_writes import (
    NON_UNDOABLE_TASK_ACTIONS,
    TASK_NON_RESTORABLE,
    TASK_WRITE_RULES,
)
from app.ai.capabilities.tasks import (
    BulkCompleteInput,
    BulkDeferInput,
    BulkDeleteInput,
    BulkRescheduleInput,
    BulkUpdateInput,
    CompleteTaskInput,
    CreateTaskInput,
    DeferTaskInput,
    DeleteTaskInput,
    ListTasksInput,
    ReorderTaskInput,
    RescheduleTaskInput,
    RestoreDeletedTasksInput,
    RestoreTasksBatchInput,
    SkipTaskInput,
    StartTaskInput,
    UpdateTaskInput,
)
from app.ai.capabilities.views import ShowViewInput
from app.ai.serialization import restorable_fields, snapshot
from app.domains.tasks.actions import ACTION_HANDLERS
from app.domains.tasks.models import Task
from app.domains.tasks.service import create_task, get_task, list_tasks


def test_registry_resolves_capabilities_by_namespaced_name():
    registry = build_default_registry()

    capability = registry.get("tasks.list")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.read
    assert "tasks" in capability.description.lower() or "task" in capability.description.lower()


def test_registry_exposes_tool_definitions_with_flat_schemas():
    registry = build_default_registry()

    definitions = {d["function"]["name"]: d for d in registry.tool_definitions()}

    assert "tasks__list" in definitions
    assert "view__show" not in definitions
    assert "assistant__report_limitation" in definitions
    assert definitions["tasks__list"]["function"]["parameters"]["type"] == "object"


def test_core_membership_is_declared_on_the_capability():
    """The registry is the single source for the always-on core (ADR-0049)."""
    registry = build_default_registry()

    assert registry.get("tasks.list").core is True
    assert registry.get("tasks.update").core is False
    assert registry.get("view.show").core is False
    core = [capability.name for capability in registry.all() if capability.core]
    assert len(core) == 18


def test_registry_resolves_by_tool_name_back_to_capability():
    registry = build_default_registry()

    assert registry.resolve_tool("tasks__list") is registry.get("tasks.list")


@pytest.mark.asyncio
async def test_list_tasks_capability_reads_tasks_from_the_domain_service(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Ship the ticket", status="confirmed"))
    db.add(Task(user_id=sample_user.id, title="Old and done", status="done"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        ListTasksInput(status="open"),
    )

    assert [task["title"] for task in result.output["tasks"]] == ["Ship the ticket"]


@pytest.mark.asyncio
async def test_list_tasks_capability_surfaces_a_view_reference(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Ship the ticket", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        ListTasksInput(),
    )

    assert len(result.views) == 1
    view = result.views[0]
    assert view.component_id == "tasks.list"
    assert view.params["tasks"][0]["title"] == "Ship the ticket"


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_by_priority(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="High priority", status="confirmed", priority=1))
    db.add(Task(user_id=sample_user.id, title="Low priority", status="confirmed", priority=5))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(priority=1))

    assert [task["title"] for task in result.output["tasks"]] == ["High priority"]


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_board_by_priority(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="High priority", status="confirmed", priority=1))
    db.add(Task(user_id=sample_user.id, title="Low priority", status="confirmed", priority=5))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        _context(db, sample_user), ListTasksInput(view="board", priority=1)
    )

    confirmed = result.views[0].params["board"]["confirmed"]
    assert [task["title"] for task in confirmed] == ["High priority"]


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_backlog_by_priority(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="High priority", status="confirmed", priority=1))
    db.add(Task(user_id=sample_user.id, title="Low priority", status="confirmed", priority=5))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        _context(db, sample_user), ListTasksInput(view="backlog", priority=1)
    )

    assert [task["title"] for task in result.views[0].params["tasks"]] == ["High priority"]


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_by_life_area(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Work", status="confirmed", life_area="work"))
    db.add(Task(user_id=sample_user.id, title="Personal", status="confirmed", life_area="personal"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(life_area="work"))

    assert [task["title"] for task in result.output["tasks"]] == ["Work"]


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_by_text_query(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Retro prep", status="confirmed"))
    db.add(
        Task(
            user_id=sample_user.id,
            title="Plan offsite",
            description="Discuss retro format",
            status="confirmed",
        )
    )
    db.add(Task(user_id=sample_user.id, title="Buy milk", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(query="RETRO"))

    assert {task["title"] for task in result.output["tasks"]} == {"Retro prep", "Plan offsite"}

    empty = await capability.run(_context(db, sample_user), ListTasksInput(query="no-such-text"))
    assert empty.output["tasks"] == []


@pytest.mark.asyncio
async def test_list_tasks_capability_filters_by_unscheduled(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Loose", status="confirmed"))
    db.add(
        Task(
            user_id=sample_user.id,
            title="Pinned",
            status="scheduled",
            scheduled_date=date(2026, 5, 5),
        )
    )
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(unscheduled=True))

    assert [task["title"] for task in result.output["tasks"]] == ["Loose"]


@pytest.mark.asyncio
async def test_list_tasks_capability_unknown_goal_is_empty_not_error(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Any", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        _context(db, sample_user), ListTasksInput(goal_id="does-not-exist")
    )

    assert result.output["tasks"] == []


@pytest.mark.asyncio
async def test_list_tasks_capability_is_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    db.add(Task(user_id=other.id, title="Not mine", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        ListTasksInput(),
    )

    assert result.output["tasks"] == []


@pytest.mark.asyncio
async def test_show_view_capability_renders_any_registered_component(db, sample_user):
    capability = build_default_registry().get("view.show")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        ShowViewInput(component_id="tasks.list", params={"tasks": [{"id": "1", "title": "A"}]}),
    )

    assert result.views == [
        ViewReference(
            component_id="tasks.list",
            title="Task list",
            params={"tasks": [{"id": "1", "title": "A"}]},
        )
    ]


@pytest.mark.asyncio
async def test_show_view_capability_rejects_an_unregistered_component(db, sample_user):
    capability = build_default_registry().get("view.show")

    with pytest.raises(ValueError, match="not registered"):
        await capability.run(
            CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
            ShowViewInput(component_id="does.not.exist"),
        )


def test_view_component_specs_declare_a_form():
    from app.ai.capabilities.views import (
        VIEW_COMPONENTS,
        get_view_component_spec,
        views_by_form,
    )

    assert VIEW_COMPONENTS
    for spec in VIEW_COMPONENTS:
        assert spec.form in ("pane", "workspace", "both"), spec.id

    assert get_view_component_spec("tasks.board").form == "both"
    assert get_view_component_spec("planner.dayCalendar").form == "pane"
    assert get_view_component_spec("does.not.exist") is None

    workspace_ids = {spec.id for spec in views_by_form("workspace")}
    assert "tasks.board" in workspace_ids
    assert "planner.dayCalendar" not in workspace_ids

    pane_ids = {spec.id for spec in views_by_form("pane")}
    assert {"planner.dayCalendar", "tasks.backlog"} <= pane_ids
    assert "assistant.confirmation" in pane_ids


def test_goals_view_component_declares_its_action_allowlist():
    from app.ai.capabilities.views import get_view_component_spec

    registry = build_default_registry()

    goals = get_view_component_spec("goals.list")
    assert goals is not None
    assert goals.actions["status"].capability == "goals.update"
    assert goals.actions["delete"].capability == "goals.delete"
    # Guidelines are rule memories now (#552): no guideline list is declared.
    assert get_view_component_spec("guidelines.list") is None

    for capability_name in ("goals.update", "goals.delete"):
        assert registry.get(capability_name) is not None, capability_name


def test_write_and_destructive_capabilities_declare_their_scopes():
    registry = build_default_registry()

    assert registry.get("tasks.create").permission_scope is PermissionScope.write
    assert registry.get("tasks.delete").permission_scope is PermissionScope.destructive


@pytest.mark.asyncio
async def test_create_task_capability_persists_the_task_and_offers_an_undo(db, sample_user):
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        CreateTaskInput(title="Ship ticket 25"),
    )

    tasks = await list_tasks(db, sample_user.id)
    assert [task.title for task in tasks] == ["Ship ticket 25"]
    assert result.output["title"] == "Ship ticket 25"
    assert result.undo is not None
    assert result.undo.capability == "tasks.delete"
    assert result.undo.params == {"task_id": result.output["task_id"]}


@pytest.mark.asyncio
async def test_create_task_capability_uses_the_dispatcher_status_default(db, sample_user):
    """The Capability no longer falls back to the model's ``pending_review``:
    it inherits the create dispatcher's ``confirmed``/``scheduled`` default."""
    capability = build_default_registry().get("tasks.create")
    context = CapabilityContext(db=db, user_id=sample_user.id, today=date.today())

    unscheduled = await capability.run(context, CreateTaskInput(title="Unscheduled"))
    unscheduled_task = await get_task(db, sample_user.id, unscheduled.output["task_id"])
    assert unscheduled_task.status == "confirmed"

    scheduled = await capability.run(
        context, CreateTaskInput(title="Scheduled", scheduled_date=date(2026, 5, 3))
    )
    scheduled_task = await get_task(db, sample_user.id, scheduled.output["task_id"])
    assert scheduled_task.status == "scheduled"


@pytest.mark.asyncio
async def test_delete_task_capability_removes_the_task(db, sample_user):
    task = Task(user_id=sample_user.id, title="Delete me", status="confirmed")
    db.add(task)
    await db.flush()

    capability = build_default_registry().get("tasks.delete")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id, today=date.today()),
        DeleteTaskInput(task_id=task.id),
    )

    assert await get_task(db, sample_user.id, task.id) is None
    assert result.output["task_id"] == task.id


def _context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id, today=date.today())


async def _apply_undo(db, sample_user, result):
    """Run the undo Capability a write returned, as the undo route would."""
    registry = build_default_registry()
    undo = registry.get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, sample_user), params)


def test_task_write_capabilities_declare_write_scope_and_are_undoable():
    registry = build_default_registry()

    for name in (
        "tasks.update",
        "tasks.reschedule",
        "tasks.complete",
        "tasks.skip",
        "tasks.start",
        "tasks.defer",
        "tasks.reorder",
    ):
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.write, name


def test_restore_capability_is_registered_but_hidden_from_the_model():
    registry = build_default_registry()

    assert registry.get("tasks.restore") is not None
    assert registry.get("tasks.restore").permission_scope is PermissionScope.write
    assert registry.get("tasks.restore_deleted") is not None
    assert registry.get("tasks.restore_deleted").permission_scope is PermissionScope.write
    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "tasks__restore" not in tool_names
    assert "tasks__restore_deleted" not in tool_names


@pytest.mark.asyncio
async def test_delete_task_capability_offers_a_restore_deleted_undo(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Delete me", "status": "confirmed"})
    capability = build_default_registry().get("tasks.delete")

    result = await capability.run(_context(db, sample_user), DeleteTaskInput(task_id=task.id))

    assert await get_task(db, sample_user.id, task.id) is None
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_deleted"
    assert result.undo.params == {"task_ids": [task.id]}


@pytest.mark.asyncio
async def test_restore_deleted_capability_restores_the_task(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Bring me back", "status": "confirmed"})
    registry = build_default_registry()
    await registry.get("tasks.delete").run(
        _context(db, sample_user), DeleteTaskInput(task_id=task.id)
    )

    result = await registry.get("tasks.restore_deleted").run(
        _context(db, sample_user), RestoreDeletedTasksInput(task_ids=[task.id])
    )

    assert result.output["task_ids"] == [task.id]
    restored = await get_task(db, sample_user.id, task.id)
    assert restored is not None
    assert restored.deleted_at is None


@pytest.mark.asyncio
async def test_update_task_capability_changes_fields_and_is_reversible(db, sample_user):
    task = await create_task(
        db, sample_user.id, {"title": "Old title", "priority": 3, "status": "confirmed"}
    )

    capability = build_default_registry().get("tasks.update")
    result = await capability.run(
        _context(db, sample_user),
        UpdateTaskInput(task_id=task.id, title="New title", priority=1),
    )

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.title == "New title"
    assert updated.priority == 1
    assert result.output["task_id"] == task.id
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore"
    assert result.undo.params["title"] == "Old title"
    assert result.undo.params["priority"] == 3

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, task.id)
    assert restored.title == "Old title"
    assert restored.priority == 3


@pytest.mark.asyncio
async def test_reschedule_task_capability_schedules_and_is_reversible(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Call the bank", "status": "confirmed"})

    capability = build_default_registry().get("tasks.reschedule")
    result = await capability.run(
        _context(db, sample_user),
        RescheduleTaskInput(
            task_id=task.id, scheduled_date=date(2026, 9, 20), scheduled_time=time(14, 30)
        ),
    )

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.status == "scheduled"
    assert updated.scheduled_date == date(2026, 9, 20)
    assert updated.scheduled_time == time(14, 30)

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, task.id)
    assert restored.status == "confirmed"
    assert restored.scheduled_date is None
    assert restored.scheduled_time is None


@pytest.mark.asyncio
async def test_undo_of_a_reschedule_resyncs_reminders_and_declares_the_tasks_effect(
    db, sample_user
):
    """The inverse of a task write runs the same obligations as the write.

    A forward reschedule schedules a reminder and declares the ``tasks`` Effect;
    undoing it must cancel that reminder and declare the same Effect.
    """
    from sqlalchemy import select

    from app.core.effects import begin_effects, drain_effects
    from app.domains.notifications.models import Notification

    task = await create_task(db, sample_user.id, {"title": "Call the bank", "status": "confirmed"})

    result = (
        await build_default_registry()
        .get("tasks.reschedule")
        .run(
            _context(db, sample_user),
            RescheduleTaskInput(
                task_id=task.id,
                scheduled_date=date.today() + timedelta(days=1),
                scheduled_time=time(9, 0),
            ),
        )
    )
    rows = list((await db.execute(select(Notification))).scalars().all())
    assert [(row.kind, row.status) for row in rows] == [("task_reminder", "pending")]

    begin_effects()
    await _apply_undo(db, sample_user, result)
    effects = drain_effects()

    rows = list((await db.execute(select(Notification))).scalars().all())
    assert [row.status for row in rows] == ["cancelled"]
    assert "tasks" in effects


@pytest.mark.asyncio
async def test_undo_of_a_bulk_complete_resyncs_reminders(db, sample_user):
    """The batch inverse also runs the write obligations, not just the effect."""
    from sqlalchemy import select

    from app.core.effects import begin_effects, drain_effects
    from app.domains.notifications.models import Notification

    task = await create_task(
        db,
        sample_user.id,
        {
            "title": "File taxes",
            "status": "confirmed",
            "due_date": date.today() + timedelta(days=2),
        },
    )
    rows = list((await db.execute(select(Notification))).scalars().all())
    assert [row.kind for row in rows] == ["task_due"]

    registry = build_default_registry()
    result = await registry.get("tasks.bulk_complete").run(
        _context(db, sample_user), BulkCompleteInput(ids=[task.id])
    )
    assert [row.status for row in (await db.execute(select(Notification))).scalars().all()] == [
        "cancelled"
    ]

    begin_effects()
    restore = registry.get("tasks.restore_batch")
    await restore.run(
        _context(db, sample_user),
        RestoreTasksBatchInput(tasks=result.undo.params["tasks"]),
    )

    assert (await get_task(db, sample_user.id, task.id)).status == "confirmed"
    rows = list((await db.execute(select(Notification))).scalars().all())
    assert [row.kind for row in rows] == ["task_due"]
    assert [row.status for row in rows] == ["pending"]
    assert "tasks" in drain_effects()


@pytest.mark.asyncio
async def test_complete_task_capability_marks_done_and_is_reversible(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Ship it", "status": "confirmed"})

    capability = build_default_registry().get("tasks.complete")
    result = await capability.run(_context(db, sample_user), CompleteTaskInput(task_id=task.id))

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.status == "done"
    assert updated.completed_at is not None

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, task.id)
    assert restored.status == "confirmed"
    assert restored.completed_at is None


@pytest.mark.asyncio
async def test_skip_task_capability_skips_and_is_reversible(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Optional thing", "status": "confirmed"})

    capability = build_default_registry().get("tasks.skip")
    result = await capability.run(
        _context(db, sample_user), SkipTaskInput(task_id=task.id, reason="Not today")
    )

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.status == "skipped"

    await _apply_undo(db, sample_user, result)

    assert (await get_task(db, sample_user.id, task.id)).status == "confirmed"


@pytest.mark.asyncio
async def test_start_task_capability_moves_to_in_progress_and_is_reversible(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Begin it", "status": "confirmed"})

    capability = build_default_registry().get("tasks.start")
    result = await capability.run(_context(db, sample_user), StartTaskInput(task_id=task.id))

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.status == "in_progress"
    assert result.output["task_id"] == task.id
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore"
    assert result.undo.params["status"] == "confirmed"

    await _apply_undo(db, sample_user, result)

    assert (await get_task(db, sample_user.id, task.id)).status == "confirmed"


@pytest.mark.asyncio
async def test_defer_task_capability_bumps_the_count_and_is_reversible(db, sample_user):
    task = await create_task(
        db,
        sample_user.id,
        {
            "title": "Dry cleaning",
            "status": "scheduled",
            "scheduled_date": date(2026, 9, 15),
        },
    )

    capability = build_default_registry().get("tasks.defer")
    result = await capability.run(
        _context(db, sample_user),
        DeferTaskInput(task_id=task.id, new_date=date(2026, 9, 17), reason="No time"),
    )

    updated = await get_task(db, sample_user.id, task.id)
    assert updated.status == "scheduled"
    assert updated.scheduled_date == date(2026, 9, 17)
    assert updated.deferred_count == 1

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, task.id)
    assert restored.scheduled_date == date(2026, 9, 15)
    assert restored.deferred_count == 0


@pytest.mark.asyncio
async def test_reorder_task_capability_moves_the_task_and_is_reversible(db, sample_user):
    moving = await create_task(db, sample_user.id, {"title": "Moving", "priority": 3})
    neighbor = await create_task(db, sample_user.id, {"title": "Neighbor", "priority": 3})
    original_rank = moving.sort_rank

    capability = build_default_registry().get("tasks.reorder")
    result = await capability.run(
        _context(db, sample_user),
        ReorderTaskInput(task_id=moving.id, after_task_id=neighbor.id),
    )

    updated = await get_task(db, sample_user.id, moving.id)
    assert updated.sort_rank > neighbor.sort_rank

    await _apply_undo(db, sample_user, result)

    assert (await get_task(db, sample_user.id, moving.id)).sort_rank == original_rank


# --- One write -> undo round trip over every undoable task action ------------
#
# Each case returns the task to act on, the Capability input, and the prior
# values its action is distinctive for. The generic assertion compares the whole
# restorable row before and after, so a rule that forgets a column fails here.


async def _update_round_trip_case(db, user_id):
    # A task already in the target band makes the priority change re-rank.
    await create_task(db, user_id, {"title": "Band leader", "priority": 1, "status": "confirmed"})
    task = await create_task(
        db, user_id, {"title": "Prior title", "priority": 3, "status": "confirmed"}
    )
    return (
        task,
        UpdateTaskInput(task_id=task.id, title="New title", priority=1),
        {"title": "Prior title", "priority": 3, "sort_rank": task.sort_rank},
    )


async def _reschedule_round_trip_case(db, user_id):
    task = await create_task(db, user_id, {"title": "Call the bank", "status": "confirmed"})
    return (
        task,
        RescheduleTaskInput(
            task_id=task.id, scheduled_date=date(2026, 9, 20), scheduled_time=time(14, 30)
        ),
        {"status": "confirmed", "scheduled_date": None, "scheduled_time": None},
    )


async def _complete_round_trip_case(db, user_id):
    task = await create_task(db, user_id, {"title": "Ship it", "status": "confirmed"})
    return (
        task,
        CompleteTaskInput(task_id=task.id),
        {"status": "confirmed", "completed_at": None},
    )


async def _skip_round_trip_case(db, user_id):
    task = await create_task(db, user_id, {"title": "Optional thing", "status": "confirmed"})
    return task, SkipTaskInput(task_id=task.id), {"status": "confirmed"}


async def _start_round_trip_case(db, user_id):
    task = await create_task(db, user_id, {"title": "Begin it", "status": "confirmed"})
    return task, StartTaskInput(task_id=task.id), {"status": "confirmed"}


async def _defer_round_trip_case(db, user_id):
    task = await create_task(
        db,
        user_id,
        {"title": "Dry cleaning", "status": "scheduled", "scheduled_date": date(2026, 9, 15)},
    )
    return (
        task,
        DeferTaskInput(task_id=task.id, new_date=date(2026, 9, 17), reason="No time"),
        {"status": "scheduled", "scheduled_date": date(2026, 9, 15), "deferred_count": 0},
    )


async def _reorder_round_trip_case(db, user_id):
    moving = await create_task(db, user_id, {"title": "Moving", "priority": 3})
    neighbor = await create_task(db, user_id, {"title": "Neighbor", "priority": 3})
    return (
        moving,
        ReorderTaskInput(task_id=moving.id, after_task_id=neighbor.id),
        {"priority": 3, "sort_rank": moving.sort_rank},
    )


_TASK_WRITE_ROUND_TRIPS = [
    ("tasks.update", _update_round_trip_case),
    ("tasks.reschedule", _reschedule_round_trip_case),
    ("tasks.complete", _complete_round_trip_case),
    ("tasks.skip", _skip_round_trip_case),
    ("tasks.start", _start_round_trip_case),
    ("tasks.defer", _defer_round_trip_case),
    ("tasks.reorder", _reorder_round_trip_case),
]


@pytest.mark.parametrize(
    ("action", "make_case"),
    _TASK_WRITE_ROUND_TRIPS,
    ids=[action for action, _ in _TASK_WRITE_ROUND_TRIPS],
)
@pytest.mark.asyncio
async def test_every_undoable_task_write_restores_the_prior_state(
    db, sample_user, action, make_case
):
    task, params, distinctive = await make_case(db, sample_user.id)
    prior_state = snapshot(task, exclude=TASK_NON_RESTORABLE)

    result = await build_default_registry().get(action).run(_context(db, sample_user), params)

    assert result.undo is not None
    assert result.undo.capability == "tasks.restore"
    changed_state = snapshot(
        await get_task(db, sample_user.id, task.id), exclude=TASK_NON_RESTORABLE
    )
    assert changed_state != prior_state, "the write changed nothing to undo"

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, task.id)
    assert restored is not None
    assert snapshot(restored, exclude=TASK_NON_RESTORABLE) == prior_state
    for attribute, value in distinctive.items():
        assert getattr(restored, attribute) == value, attribute


def test_every_undoable_task_action_has_a_write_rule():
    undoable = set(ACTION_HANDLERS) - NON_UNDOABLE_TASK_ACTIONS
    missing = undoable - set(TASK_WRITE_RULES)
    stale = set(TASK_WRITE_RULES) - undoable

    assert not missing and not stale, (
        "TASK_WRITE_RULES drifted from ACTION_HANDLERS: "
        f"missing={sorted(missing)}, stale={sorted(stale)}"
    )


def test_task_write_rules_only_name_restorable_task_columns():
    columns = set(restorable_fields(Task, TASK_NON_RESTORABLE))

    for action, rule in TASK_WRITE_RULES.items():
        assert rule.action == action
        named = set(rule.fields) | set(rule.payload_fields)
        for extra in rule.extras.values():
            named |= extra
        assert not named - columns, (
            f"{action} names non-restorable columns: {sorted(named - columns)}"
        )


@pytest.mark.asyncio
async def test_list_tasks_capability_renders_the_board_view(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Backlog item", status="confirmed"))
    db.add(Task(user_id=sample_user.id, title="Scheduled item", status="scheduled"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(view="board"))

    assert len(result.views) == 1
    view = result.views[0]
    assert view.component_id == "tasks.board"
    assert [task["title"] for task in view.params["board"]["confirmed"]] == ["Backlog item"]
    assert [task["title"] for task in view.params["board"]["scheduled"]] == ["Scheduled item"]


@pytest.mark.asyncio
async def test_list_tasks_capability_renders_the_backlog_view(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Unscheduled", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(view="backlog"))

    assert result.views[0].component_id == "tasks.backlog"
    assert [task["title"] for task in result.views[0].params["tasks"]] == ["Unscheduled"]


@pytest.mark.asyncio
async def test_list_tasks_capability_renders_the_today_view(db, sample_user):
    from app.core.time import today as today_helper

    today = await today_helper(db, sample_user.id)
    db.add(
        Task(
            user_id=sample_user.id,
            title="Today's task",
            status="scheduled",
            scheduled_date=today,
        )
    )
    db.add(
        Task(
            user_id=sample_user.id,
            title="Tomorrow's task",
            status="scheduled",
            scheduled_date=today + timedelta(days=1),
        )
    )
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(view="today"))

    assert result.views[0].component_id == "tasks.today"
    assert [task["title"] for task in result.views[0].params["tasks"]] == ["Today's task"]


async def test_list_tasks_capability_opens_the_whiteboard(db, sample_user):
    """'Show my whiteboard' renders the self-fetching board, not a claim (#580)."""
    from app.core.time import today as today_helper

    today = await today_helper(db, sample_user.id)
    db.add(Task(user_id=sample_user.id, title="On today", status="scheduled", scheduled_date=today))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(_context(db, sample_user), ListTasksInput(view="whiteboard"))

    assert result.views[0].component_id == "tasks.whiteboard"
    assert result.output["view"] == "whiteboard"
    assert [task["title"] for task in result.output["tasks"]] == ["On today"]


def test_view_component_actions_reference_registered_capabilities():
    from app.ai.capabilities.views import validate_view_components

    validate_view_components(build_default_registry())


def test_renamed_capability_breaks_view_validation():
    from app.ai.capabilities.contract import CapabilityRegistry
    from app.ai.capabilities.views import validate_view_components

    renamed = CapabilityRegistry(
        [cap for cap in build_default_registry().all() if cap.name != "goals.update"]
    )

    with pytest.raises(ValueError, match="goals.update"):
        validate_view_components(renamed)


# --- Bulk task Capabilities (#109 / #110) -----------------------------------


@pytest.mark.asyncio
async def test_bulk_complete_capability_completes_every_match_and_undoes_as_a_batch(
    db, sample_user
):
    a = await create_task(db, sample_user.id, {"title": "A", "status": "confirmed", "priority": 1})
    b = await create_task(db, sample_user.id, {"title": "B", "status": "confirmed", "priority": 1})
    c = await create_task(db, sample_user.id, {"title": "C", "status": "confirmed", "priority": 5})

    capability = build_default_registry().get("tasks.bulk_complete")
    result = await capability.run(_context(db, sample_user), BulkCompleteInput(priority=1))

    assert result.output["matched"] == 2
    assert set(result.output["task_ids"]) == {a.id, b.id}
    assert (await get_task(db, sample_user.id, a.id)).status == "done"
    assert (await get_task(db, sample_user.id, b.id)).status == "done"
    assert (await get_task(db, sample_user.id, c.id)).status == "confirmed"
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_batch"

    await _apply_undo(db, sample_user, result)

    assert (await get_task(db, sample_user.id, a.id)).status == "confirmed"
    assert (await get_task(db, sample_user.id, b.id)).status == "confirmed"
    assert (await get_task(db, sample_user.id, c.id)).status == "confirmed"


@pytest.mark.asyncio
async def test_bulk_update_capability_applies_fields_and_undoes_all(db, sample_user):
    a = await create_task(db, sample_user.id, {"title": "A", "priority": 3})
    b = await create_task(db, sample_user.id, {"title": "B", "priority": 3})

    capability = build_default_registry().get("tasks.bulk_update")
    result = await capability.run(
        _context(db, sample_user),
        BulkUpdateInput(ids=[a.id, b.id], set_priority=1, set_life_area="work"),
    )

    assert result.output["matched"] == 2
    assert set(result.output["task_ids"]) == {a.id, b.id}
    for task_id in (a.id, b.id):
        updated = await get_task(db, sample_user.id, task_id)
        assert updated.priority == 1
        assert updated.life_area == "work"
    assert result.undo.capability == "tasks.restore_batch"

    await _apply_undo(db, sample_user, result)

    for task_id in (a.id, b.id):
        restored = await get_task(db, sample_user.id, task_id)
        assert restored.priority == 3
        assert restored.life_area == "personal"


@pytest.mark.asyncio
async def test_bulk_update_capability_can_clear_nullable_fields(db, sample_user):
    a = await create_task(
        db, sample_user.id, {"title": "A", "description": "detail", "due_date": date(2026, 9, 20)}
    )

    capability = build_default_registry().get("tasks.bulk_update")
    result = await capability.run(
        _context(db, sample_user),
        BulkUpdateInput(ids=[a.id], clear_fields=["description", "due_date"]),
    )

    cleared = await get_task(db, sample_user.id, a.id)
    assert cleared.description is None
    assert cleared.due_date is None

    await _apply_undo(db, sample_user, result)

    restored = await get_task(db, sample_user.id, a.id)
    assert restored.description == "detail"
    assert restored.due_date == date(2026, 9, 20)


@pytest.mark.asyncio
async def test_bulk_update_treats_filter_fields_as_match_predicates(db, sample_user):
    urgent = await create_task(
        db, sample_user.id, {"title": "Urgent", "priority": 1, "life_area": "personal"}
    )
    later = await create_task(
        db, sample_user.id, {"title": "Later", "priority": 3, "life_area": "personal"}
    )

    capability = build_default_registry().get("tasks.bulk_update")
    result = await capability.run(
        _context(db, sample_user),
        BulkUpdateInput(priority=1, life_area="personal", set_life_area="work"),
    )

    assert result.output["task_ids"] == [urgent.id]
    assert (await get_task(db, sample_user.id, urgent.id)).life_area == "work"
    assert (await get_task(db, sample_user.id, later.id)).life_area == "personal"


@pytest.mark.asyncio
async def test_bulk_reschedule_capability_schedules_every_match_and_undoes_all(db, sample_user):
    a = await create_task(db, sample_user.id, {"title": "A", "status": "confirmed"})
    b = await create_task(db, sample_user.id, {"title": "B", "status": "confirmed"})

    capability = build_default_registry().get("tasks.bulk_reschedule")
    result = await capability.run(
        _context(db, sample_user),
        BulkRescheduleInput(
            ids=[a.id, b.id], scheduled_date=date(2026, 9, 20), scheduled_time=time(9, 0)
        ),
    )

    for task_id in (a.id, b.id):
        updated = await get_task(db, sample_user.id, task_id)
        assert updated.status == "scheduled"
        assert updated.scheduled_date == date(2026, 9, 20)
        assert updated.scheduled_time == time(9, 0)

    await _apply_undo(db, sample_user, result)

    for task_id in (a.id, b.id):
        restored = await get_task(db, sample_user.id, task_id)
        assert restored.status == "confirmed"
        assert restored.scheduled_date is None


@pytest.mark.asyncio
async def test_bulk_defer_capability_defers_every_match_and_undoes_all(db, sample_user):
    a = await create_task(
        db,
        sample_user.id,
        {"title": "A", "status": "scheduled", "scheduled_date": date(2026, 9, 15)},
    )
    b = await create_task(
        db,
        sample_user.id,
        {"title": "B", "status": "scheduled", "scheduled_date": date(2026, 9, 15)},
    )

    capability = build_default_registry().get("tasks.bulk_defer")
    result = await capability.run(
        _context(db, sample_user),
        BulkDeferInput(ids=[a.id, b.id], new_date=date(2026, 9, 17), reason="slipped"),
    )

    for task_id in (a.id, b.id):
        updated = await get_task(db, sample_user.id, task_id)
        assert updated.scheduled_date == date(2026, 9, 17)
        assert updated.deferred_count == 1

    await _apply_undo(db, sample_user, result)

    for task_id in (a.id, b.id):
        restored = await get_task(db, sample_user.id, task_id)
        assert restored.scheduled_date == date(2026, 9, 15)
        assert restored.deferred_count == 0


@pytest.mark.asyncio
async def test_bulk_delete_capability_soft_deletes_every_match_and_undoes_as_a_batch(
    db, sample_user
):
    a = await create_task(db, sample_user.id, {"title": "A", "status": "confirmed"})
    b = await create_task(db, sample_user.id, {"title": "B", "status": "confirmed"})
    c = await create_task(db, sample_user.id, {"title": "C", "status": "confirmed", "priority": 5})

    capability = build_default_registry().get("tasks.bulk_delete")
    result = await capability.run(_context(db, sample_user), BulkDeleteInput(priority=3))

    assert result.output["matched"] == 2
    assert await get_task(db, sample_user.id, a.id) is None
    assert await get_task(db, sample_user.id, b.id) is None
    assert await get_task(db, sample_user.id, c.id) is not None
    assert result.undo is not None
    assert result.undo.capability == "tasks.restore_deleted"
    assert set(result.undo.params["task_ids"]) == {a.id, b.id}

    await _apply_undo(db, sample_user, result)

    assert await get_task(db, sample_user.id, a.id) is not None
    assert await get_task(db, sample_user.id, b.id) is not None


@pytest.mark.asyncio
async def test_bulk_verbs_report_an_empty_match_set_without_an_undo(db, sample_user):
    await create_task(db, sample_user.id, {"title": "A", "priority": 5})
    registry = build_default_registry()

    complete = await registry.get("tasks.bulk_complete").run(
        _context(db, sample_user), BulkCompleteInput(ids=[])
    )
    assert complete.output == {"matched": 0, "task_ids": []}
    assert complete.undo is None

    deferred = await registry.get("tasks.bulk_defer").run(
        _context(db, sample_user), BulkDeferInput(priority=1)
    )
    assert deferred.output["matched"] == 0
    assert deferred.undo is None


@pytest.mark.asyncio
async def test_bulk_ids_filter_is_composed_with_other_predicates(db, sample_user):
    work = await create_task(
        db, sample_user.id, {"title": "Work", "status": "confirmed", "life_area": "work"}
    )
    personal = await create_task(
        db, sample_user.id, {"title": "Personal", "status": "confirmed", "life_area": "personal"}
    )

    capability = build_default_registry().get("tasks.bulk_complete")
    result = await capability.run(
        _context(db, sample_user), BulkCompleteInput(ids=[work.id, personal.id], life_area="work")
    )

    assert result.output["task_ids"] == [work.id]
    assert (await get_task(db, sample_user.id, work.id)).status == "done"
    assert (await get_task(db, sample_user.id, personal.id)).status == "confirmed"


@pytest.mark.asyncio
async def test_restore_batch_capability_restores_many_tasks(db, sample_user):
    a = await create_task(db, sample_user.id, {"title": "A", "status": "confirmed"})
    b = await create_task(db, sample_user.id, {"title": "B", "status": "confirmed"})
    registry = build_default_registry()
    result = await registry.get("tasks.bulk_complete").run(
        _context(db, sample_user), BulkCompleteInput(ids=[a.id, b.id])
    )

    snapshots = result.undo.params["tasks"]
    restore = registry.get("tasks.restore_batch")
    restored = await restore.run(_context(db, sample_user), RestoreTasksBatchInput(tasks=snapshots))

    assert set(restored.output["task_ids"]) == {a.id, b.id}
    assert (await get_task(db, sample_user.id, a.id)).status == "confirmed"
    assert (await get_task(db, sample_user.id, b.id)).status == "confirmed"


def test_bulk_capabilities_declare_scope_and_are_registered_hidden_or_not():
    registry = build_default_registry()

    assert registry.get("tasks.bulk_delete").permission_scope is PermissionScope.destructive
    for name in (
        "tasks.bulk_complete",
        "tasks.bulk_update",
        "tasks.bulk_reschedule",
        "tasks.bulk_defer",
    ):
        assert registry.get(name).permission_scope is PermissionScope.write, name

    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "tasks__bulk_delete" in tool_names
    assert "tasks__restore_batch" not in tool_names


def test_a_day_param_names_an_optional_date_field_on_a_write():
    """``Capability.day_param`` is the log's own day; a journal choice fills it (#549)."""
    import typing

    from app.ai.capabilities.contract import PermissionScope

    declared = {}
    for capability in build_default_registry().all():
        if capability.day_param is None:
            continue
        field_info = capability.input_schema.model_fields[capability.day_param]
        assert capability.permission_scope is PermissionScope.write, capability.name
        assert not field_info.is_required(), capability.name
        assert date in typing.get_args(field_info.annotation), capability.name
        declared[capability.name] = capability.day_param
    assert declared == {
        "finance.log_expense": "occurred_on",
        "fitness.log_weight": "date",
        "fitness.log_workout": "date",
        "health.log_episode": "date",
        "nutrition.log_meal": "date",
        "sleep.log": "date",
        "tasks.log_quota": "day",
    }


async def test_tasks_list_today_matches_home_today_zone(db, sample_user):
    """ "What's on my plate today" is Home's TODAY zone: carried (earlier-dated) open tasks too."""
    from app.core.time import today as today_helper

    today = await today_helper(db, sample_user.id)
    for title, delta, status in [
        ("Due today", 0, "scheduled"),
        ("Carried over", -2, "scheduled"),
        ("Tomorrow", 1, "scheduled"),
        ("Already done", 0, "done"),
    ]:
        db.add(
            Task(
                user_id=sample_user.id,
                title=title,
                status=status,
                scheduled_date=today + timedelta(days=delta),
            )
        )
    await db.flush()

    result = (
        await build_default_registry()
        .get("tasks.list")
        .run(_context(db, sample_user), ListTasksInput(view="today"))
    )

    titles = {t["title"] for t in result.output["tasks"]}
    assert titles == {"Due today", "Carried over"}
    carried = [t for t in result.output["tasks"] if t["id"] in result.output["carried_ids"]]
    assert [t["title"] for t in carried] == ["Carried over"]
