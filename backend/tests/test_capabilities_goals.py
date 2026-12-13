"""Seam 2: the goal Capabilities.

Each Capability's `run` is exercised against the real test database, asserting
the domain effect, the View Reference it surfaces, and that its UndoSpec is
executable. The underlying service already has its own suite under
`tests/domains/test_goals.py`.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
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
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.goals import service as goals_service
from app.domains.goals.service import get_goal
from app.domains.tasks.models import Task, TaskSeries


def _ctx(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _create_goal(db, user, **fields):
    data = {"category": "general", **fields}
    return await goals_service.create_goal(db, user.id, data)


async def _create_commitment(db, user, goal_id, *, title="Study 1 lecture"):
    """A goal-linked daily series with every elapsed day of the week planned."""
    today_d = await today_helper(db, user.id)
    week_start, _ = week_span(today_d)
    series = TaskSeries(
        user_id=user.id,
        title=title,
        freq="daily",
        interval=1,
        start_date=week_start,
        goal_id=goal_id,
    )
    db.add(series)
    await db.flush()
    # Earlier this week reads as a user skip; today is done, and the rest of the
    # week derives from the rule.
    for offset in range(today_d.weekday()):
        db.add(
            Task(
                user_id=user.id,
                title=title,
                status="skipped",
                scheduled_date=week_start + timedelta(days=offset),
                series_id=series.id,
                goal_id=goal_id,
            )
        )
    db.add(
        Task(
            user_id=user.id,
            title=title,
            status="done",
            scheduled_date=today_d,
            series_id=series.id,
            goal_id=goal_id,
            completed_at=datetime.now(UTC),
        )
    )
    await db.flush()
    return series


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


def test_goal_capabilities_declare_their_scopes():
    registry = build_default_registry()

    assert registry.get("goals.list").permission_scope is PermissionScope.read
    assert registry.get("goals.create").permission_scope is PermissionScope.write
    assert registry.get("goals.update").permission_scope is PermissionScope.write
    assert registry.get("goals.delete").permission_scope is PermissionScope.destructive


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
    marathon = await _create_goal(
        db, sample_user, name="Run a marathon", target_value=42.2, target_unit="km"
    )
    reading = await _create_goal(db, sample_user, name="Read more", status="inactive")
    # Goals list oldest first; one transaction gives both the same created_at.
    marathon.created_at = datetime(2026, 1, 1, 9, 0)
    reading.created_at = datetime(2026, 1, 2, 9, 0)
    await db.flush()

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
    # Additive: a goal with no commitment still carries an explicit empty list.
    assert result.views[0].params["goals"][0]["commitments"] == []


@pytest.mark.asyncio
async def test_list_goals_capability_includes_week_commitments(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Learn RL")
    series = await _create_commitment(db, sample_user, goal.id)
    await _create_goal(db, sample_user, name="No commitments")

    capability = build_default_registry().get("goals.list")
    result = await capability.run(_ctx(db, sample_user), ListGoalsInput())

    goals = result.output["goals"]
    learn = next(goal for goal in goals if goal["name"] == "Learn RL")
    plain = next(goal for goal in goals if goal["name"] == "No commitments")
    [commitment] = learn["commitments"]
    today_d = await today_helper(db, sample_user.id)
    assert commitment["series_id"] == series.id
    assert commitment["goal_id"] == goal.id
    assert commitment["title"] == "Study 1 lecture"
    assert commitment["cadence"] == "Daily"
    assert commitment["since"] == series.start_date.isoformat()
    assert commitment["stopped_at"] is None
    assert commitment["planned_this_week"] == 7
    assert commitment["done_this_week"] == 1
    # Today is done, so only the remaining days of the week are still left.
    assert commitment["left_this_week"] == 6 - today_d.weekday()
    assert len(commitment["states"]) == 7
    assert any(state["state"] == "done" for state in commitment["states"])
    assert plain["commitments"] == []
    # The Pane and the Goals page read the same payload.
    assert result.views[0].params["goals"] == goals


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
async def test_update_goal_undo_restores_an_empty_deadline(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Run")
    assert goal.deadline is None

    capability = build_default_registry().get("goals.update")
    result = await capability.run(
        _ctx(db, sample_user),
        UpdateGoalInput(goal_id=goal.id, deadline=date(2027, 1, 1)),
    )
    assert (await get_goal(db, sample_user.id, goal.id)).deadline == date(2027, 1, 1)
    assert result.undo.params["deadline"] is None

    await _undo(db, sample_user, result)
    assert (await get_goal(db, sample_user.id, goal.id)).deadline is None


@pytest.mark.asyncio
async def test_update_goal_clears_fields_with_an_explicit_null(db, sample_user):
    goal = await _create_goal(
        db,
        sample_user,
        name="Run",
        description="Long detail",
        deadline=date(2027, 1, 1),
        target_value=10.0,
        target_unit="km",
    )

    capability = build_default_registry().get("goals.update")
    result = await capability.run(
        _ctx(db, sample_user),
        UpdateGoalInput.model_validate(
            {
                "goal_id": goal.id,
                "description": None,
                "deadline": None,
                "target_value": None,
                "target_unit": None,
            }
        ),
    )
    cleared = await get_goal(db, sample_user.id, goal.id)
    assert cleared.description == ""
    assert cleared.deadline is None
    assert cleared.target_value is None
    assert cleared.target_unit is None
    assert cleared.name == "Run"

    await _undo(db, sample_user, result)
    restored = await get_goal(db, sample_user.id, goal.id)
    assert restored.description == "Long detail"
    assert restored.deadline == date(2027, 1, 1)
    assert restored.target_value == 10.0
    assert restored.target_unit == "km"


@pytest.mark.asyncio
async def test_update_goal_null_name_is_ignored_not_cleared(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Keep me")
    capability = build_default_registry().get("goals.update")
    await capability.run(
        _ctx(db, sample_user),
        UpdateGoalInput.model_validate({"goal_id": goal.id, "name": None, "why": "new"}),
    )
    after = await get_goal(db, sample_user.id, goal.id)
    assert after.name == "Keep me"
    assert after.why == "new"


@pytest.mark.asyncio
async def test_update_goal_status_goes_through_the_one_status_path(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Ship")
    capability = build_default_registry().get("goals.update")

    result = await capability.run(
        _ctx(db, sample_user), UpdateGoalInput(goal_id=goal.id, status="completed")
    )
    assert (await get_goal(db, sample_user.id, goal.id)).finished_at is not None

    await _undo(db, sample_user, result)
    back = await get_goal(db, sample_user.id, goal.id)
    assert back.status == "active"
    assert back.finished_at is None


def test_update_goal_rejects_an_unknown_status():
    with pytest.raises(ValueError):
        UpdateGoalInput(goal_id="g", status="bogus")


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


async def test_delete_goal_preview_names_the_commitments_that_keep_running(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Read more")
    await _create_commitment(db, sample_user, goal.id, title="Read 10 pages")

    capability = build_default_registry().get("goals.delete")
    preview = await capability.preview(_ctx(db, sample_user), DeleteGoalInput(goal_id=goal.id))

    assert preview.stage is True
    assert "1 habit" in preview.summary
    assert "keep repeating as ordinary tasks" in preview.summary
    assert [item.label for item in preview.items] == ["Read more"]


async def test_delete_goal_preview_reports_a_missing_goal_without_staging(db, sample_user):
    capability = build_default_registry().get("goals.delete")
    preview = await capability.preview(_ctx(db, sample_user), DeleteGoalInput(goal_id="nope"))

    assert preview.stage is False


async def test_delete_goal_detaches_commitments_and_keeps_them_repeating(db, sample_user):
    goal = await _create_goal(db, sample_user, name="Read more")
    await _create_commitment(db, sample_user, goal.id, title="Read 10 pages")

    capability = build_default_registry().get("goals.delete")
    result = await capability.run(_ctx(db, sample_user), DeleteGoalInput(goal_id=goal.id))

    assert result.output["commitments_detached"] == 1
    assert await get_goal(db, sample_user.id, goal.id) is None
    series_rows = (
        (await db.execute(select(TaskSeries).where(TaskSeries.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert [row.goal_id for row in series_rows] == [None]
    assert series_rows[0].ended_at is None  # still repeating, now as an ordinary task
    occurrences = (
        (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    )
    assert occurrences
    assert all(row.goal_id is None for row in occurrences)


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


def test_goals_list_description_mentions_the_weeks_habits():
    """The Assistant's tool schema must say the payload can answer "how's it going?"."""
    from app.ai.capabilities.goals import list_goals_capability

    assert "habits" in list_goals_capability.description
    assert "week" in list_goals_capability.description
