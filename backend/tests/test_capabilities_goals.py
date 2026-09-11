"""Seam 2: the goal Capabilities.

Each Capability's `run` is exercised against the real test database, asserting
the domain effect, the View Reference it surfaces, and that its UndoSpec is
executable. The underlying service already has its own suite under
`tests/domains/test_goals.py`.
"""

import pytest

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    ModelTier,
    PermissionScope,
)
from app.ai.capabilities.goals import (
    CreateGoalInput,
    DeleteGoalInput,
    ListGoalsInput,
    UpdateGoalInput,
)
from app.ai.capabilities.views import ShowViewInput
from app.ai.llm import ChatChunk, ToolCall
from app.ai.trust import run_capability
from app.domains.goals import service as goals_service
from app.domains.goals.service import get_goal


def _ctx(db, user):
    return CapabilityContext(db=db, user_id=user.id)


async def _create_goal(db, user, **fields):
    data = {"category": "general", **fields}
    return await goals_service.create_goal(db, user.id, data)


async def _undo(db, user, result):
    registry = build_default_registry()
    undo_capability = registry.get(result.undo.capability)
    await run_capability(
        db,
        user_id=user.id,
        conversation_id=None,
        capability=undo_capability,
        params=undo_capability.input_schema.model_validate(result.undo.params),
    )


def test_goal_capabilities_declare_their_scopes_and_tiers():
    registry = build_default_registry()

    assert registry.get("goals.list").permission_scope is PermissionScope.read
    assert registry.get("goals.create").permission_scope is PermissionScope.write
    assert registry.get("goals.update").permission_scope is PermissionScope.write
    assert registry.get("goals.delete").permission_scope is PermissionScope.destructive
    assert registry.get("goals.list").model_tier is ModelTier.fast


@pytest.mark.asyncio
async def test_goals_list_view_component_is_registered(db, sample_user):
    capability = build_default_registry().get("view.show")

    result = await capability.run(
        _ctx(db, sample_user),
        ShowViewInput(component_id="goals.list", params={"goals": []}),
    )

    assert result.views[0].component_id == "goals.list"


@pytest.mark.asyncio
async def test_list_goals_capability_reads_goals_and_surfaces_a_view(db, sample_user):
    await _create_goal(db, sample_user, name="Run a marathon", target_value=42.2, target_unit="km")
    await _create_goal(db, sample_user, name="Read more", status="inactive")

    capability = build_default_registry().get("goals.list")
    result = await capability.run(_ctx(db, sample_user), ListGoalsInput())

    assert [goal["name"] for goal in result.output["goals"]] == [
        "Run a marathon",
        "Read more",
    ]
    assert len(result.views) == 1
    assert result.views[0].component_id == "goals.list"
    assert result.views[0].params["goals"][0]["name"] == "Run a marathon"
    assert result.views[0].params["goals"][0]["target_value"] == 42.2


@pytest.mark.asyncio
async def test_list_goals_capability_filters_by_status(db, sample_user):
    await _create_goal(db, sample_user, name="Active goal")
    await _create_goal(db, sample_user, name="Old goal", status="inactive")

    capability = build_default_registry().get("goals.list")
    result = await capability.run(_ctx(db, sample_user), ListGoalsInput(status="inactive"))

    assert [goal["name"] for goal in result.output["goals"]] == ["Old goal"]


@pytest.mark.asyncio
async def test_create_goal_capability_persists_and_offers_an_undo(db, sample_user):
    capability = build_default_registry().get("goals.create")

    result = await capability.run(
        _ctx(db, sample_user),
        CreateGoalInput(name="Ship ticket 29", life_area="work", target_value=1),
    )

    goals = await goals_service.list_goals(db, sample_user.id)
    assert [goal.name for goal in goals] == ["Ship ticket 29"]
    assert goals[0].life_area == "work"
    assert result.output["status"] == "active"
    assert result.undo is not None
    assert result.undo.capability == "goals.delete"
    assert result.undo.params == {"goal_id": result.output["goal_id"]}

    await _undo(db, sample_user, result)
    assert await get_goal(db, sample_user.id, result.output["goal_id"]) is None


@pytest.mark.asyncio
async def test_update_goal_capability_persists_and_undo_restores_prior_values(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Old name", why="because")

    capability = build_default_registry().get("goals.update")
    result = await capability.run(
        _ctx(db, sample_user),
        UpdateGoalInput(goal_id=goal.id, name="New name", status="completed"),
    )

    assert result.output["name"] == "New name"
    updated = await get_goal(db, sample_user.id, goal.id)
    assert updated.name == "New name"
    assert updated.status == "completed"
    assert result.undo is not None
    assert result.undo.capability == "goals.update"
    assert result.undo.params["goal_id"] == goal.id
    assert result.undo.params["name"] == "Old name"
    assert result.undo.params["status"] == "active"

    await _undo(db, sample_user, result)
    restored = await get_goal(db, sample_user.id, goal.id)
    assert restored.name == "Old name"
    assert restored.status == "active"


@pytest.mark.asyncio
async def test_update_goal_capability_rejects_a_missing_goal(db, sample_user):
    capability = build_default_registry().get("goals.update")

    with pytest.raises(ValueError, match="not found"):
        await capability.run(
            _ctx(db, sample_user),
            UpdateGoalInput(goal_id="missing", name="Nope"),
        )


@pytest.mark.asyncio
async def test_delete_goal_capability_removes_the_goal(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Delete me")

    capability = build_default_registry().get("goals.delete")
    result = await capability.run(_ctx(db, sample_user), DeleteGoalInput(goal_id=goal.id))

    assert await get_goal(db, sample_user.id, goal.id) is None
    assert result.output["goal_id"] == goal.id
    assert result.output["name"] == "Delete me"


class _ToolCallingLLM:
    """Scripted model: first step calls the Capability, second answers in prose."""

    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        if len(self.calls) == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="Here are your goals.")


@pytest.mark.asyncio
async def test_goals_are_reachable_conversationally_and_render_a_view(db, sample_user):
    await _create_goal(db, sample_user, name="Run a marathon")

    llm = _ToolCallingLLM("goals__list", {})
    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show my goals", llm, build_default_registry()
        )
    ]

    view_events = [event for event in events if event.type == "view"]
    assert len(view_events) == 1
    assert view_events[0].view.component_id == "goals.list"
    assert view_events[0].view.params["goals"][0]["name"] == "Run a marathon"
