"""Seam 2: the Capability contract.

Each Capability's `run` is exercised against the real test database, asserting
the domain effect (or the View Reference it surfaces). These are wiring tests —
the underlying domain services already have their own suites.
"""

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    ModelTier,
    PermissionScope,
    ViewReference,
)
from app.ai.capabilities.tasks import (
    CreateTaskInput,
    DeleteTaskInput,
    ListTasksInput,
)
from app.ai.capabilities.views import ShowViewInput
from app.domains.tasks.models import Task
from app.domains.tasks.service import get_task, list_tasks


def test_registry_resolves_capabilities_by_namespaced_name():
    registry = build_default_registry()

    capability = registry.get("tasks.list")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.read
    assert capability.model_tier is ModelTier.fast
    assert "tasks" in capability.description.lower() or "task" in capability.description.lower()


def test_registry_exposes_tool_definitions_with_flat_schemas():
    registry = build_default_registry()

    definitions = {d["function"]["name"]: d for d in registry.tool_definitions()}

    assert "tasks__list" in definitions
    assert "view__show" in definitions
    assert "assistant__report_limitation" in definitions
    assert definitions["tasks__list"]["function"]["parameters"]["type"] == "object"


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
        CapabilityContext(db=db, user_id=sample_user.id),
        ListTasksInput(status="open"),
    )

    assert [task["title"] for task in result.output["tasks"]] == ["Ship the ticket"]


@pytest.mark.asyncio
async def test_list_tasks_capability_surfaces_a_view_reference(db, sample_user):
    db.add(Task(user_id=sample_user.id, title="Ship the ticket", status="confirmed"))
    await db.flush()

    capability = build_default_registry().get("tasks.list")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id),
        ListTasksInput(),
    )

    assert len(result.views) == 1
    view = result.views[0]
    assert view.component_id == "tasks.list"
    assert view.params["tasks"][0]["title"] == "Ship the ticket"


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
        CapabilityContext(db=db, user_id=sample_user.id),
        ListTasksInput(),
    )

    assert result.output["tasks"] == []


@pytest.mark.asyncio
async def test_show_view_capability_renders_any_registered_component(db, sample_user):
    capability = build_default_registry().get("view.show")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id),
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
            CapabilityContext(db=db, user_id=sample_user.id),
            ShowViewInput(component_id="does.not.exist"),
        )


def test_write_and_destructive_capabilities_declare_their_scopes():
    registry = build_default_registry()

    assert registry.get("tasks.create").permission_scope is PermissionScope.write
    assert registry.get("tasks.delete").permission_scope is PermissionScope.destructive


@pytest.mark.asyncio
async def test_create_task_capability_persists_the_task_and_offers_an_undo(db, sample_user):
    capability = build_default_registry().get("tasks.create")

    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id),
        CreateTaskInput(title="Ship ticket 25"),
    )

    tasks = await list_tasks(db, sample_user.id)
    assert [task.title for task in tasks] == ["Ship ticket 25"]
    assert result.output["title"] == "Ship ticket 25"
    assert result.undo is not None
    assert result.undo.capability == "tasks.delete"
    assert result.undo.params == {"task_id": result.output["task_id"]}


@pytest.mark.asyncio
async def test_delete_task_capability_removes_the_task(db, sample_user):
    task = Task(user_id=sample_user.id, title="Delete me", status="confirmed")
    db.add(task)
    await db.flush()

    capability = build_default_registry().get("tasks.delete")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id),
        DeleteTaskInput(task_id=task.id),
    )

    assert await get_task(db, sample_user.id, task.id) is None
    assert result.output["task_id"] == task.id
