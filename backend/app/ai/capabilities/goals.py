"""Capabilities over the goals domain.

Thin wrappers over `app.domains.goals.service`; no domain logic lives here. The
list Capability surfaces the `goals.list` View Component from real goal rows, and
the write Capabilities declare an ``UndoSpec`` so the Assistant can offer undo.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
    ViewReference,
)
from app.domains.goals import service as goals_service

LifeArea = Literal["work", "personal"]


def _jsonable(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    return value


class ListGoalsInput(BaseModel):
    status: str | None = Field(
        default=None,
        description=(
            "Optional status filter: 'active', 'inactive', or 'completed'. Omit to list every goal."
        ),
    )


class GoalSummary(BaseModel):
    id: str
    name: str
    description: str
    why: str
    category: str
    life_area: str
    parent_goal_id: str | None = None
    status: str
    current_value: float
    target_value: float | None = None
    target_unit: str | None = None
    deadline: date | None = None


class ListGoalsOutput(BaseModel):
    goals: list[GoalSummary]


async def _run_list(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ListGoalsInput)
    goals = await goals_service.list_goals(context.db, context.user_id)
    if params.status is not None:
        goals = [goal for goal in goals if goal.status == params.status]
    summaries = [
        GoalSummary(
            id=goal.id,
            name=goal.name,
            description=goal.description,
            why=goal.why,
            category=goal.category,
            life_area=goal.life_area,
            parent_goal_id=goal.parent_goal_id,
            status=goal.status,
            current_value=goal.current_value,
            target_value=goal.target_value,
            target_unit=goal.target_unit,
            deadline=goal.deadline,
        )
        for goal in goals
    ]
    payload = ListGoalsOutput(goals=summaries).model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id="goals.list",
                title="Goal list",
                params={"goals": payload["goals"]},
            )
        ],
    )


list_goals_capability = Capability(
    name="goals.list",
    description=(
        "List the user's goals with their status and progress, optionally "
        "filtered by status. Use this whenever the user asks to see, find, or "
        "review their goals."
    ),
    input_schema=ListGoalsInput,
    output_schema=ListGoalsOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run_list,
)


class CreateGoalInput(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Short goal name.")
    description: str = Field(default="", description="Optional longer detail.")
    why: str = Field(default="", description="Why this goal matters to the user.")
    category: str = Field(default="general", description="Free-form goal category.")
    life_area: LifeArea | None = Field(
        default=None, description="'work' or 'personal'; defaults to personal."
    )
    parent_goal_id: str | None = Field(default=None, description="Optional id of a parent goal.")
    target_value: float | None = Field(default=None, description="Optional numeric target.")
    target_unit: str | None = Field(default=None, description="Unit for the target, e.g. 'km'.")
    deadline: date | None = Field(default=None, description="Optional target date.")


class CreateGoalOutput(BaseModel):
    goal_id: str
    name: str
    status: str


async def _run_create(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, CreateGoalInput)
    data = params.model_dump(mode="json", exclude_none=True)
    goal = await goals_service.create_goal(context.db, context.user_id, data)
    output = CreateGoalOutput(goal_id=goal.id, name=goal.name, status=goal.status)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="goals.delete", params={"goal_id": goal.id}),
    )


create_goal_capability = Capability(
    name="goals.create",
    description=(
        "Create a new goal. Use this when the user asks to add, set, or capture "
        "a goal. The write applies immediately and can be undone."
    ),
    input_schema=CreateGoalInput,
    output_schema=CreateGoalOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_create,
)


class UpdateGoalInput(BaseModel):
    goal_id: str = Field(description="Id of the goal to update.")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    why: str | None = None
    category: str | None = None
    life_area: LifeArea | None = None
    parent_goal_id: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float | None = Field(default=None, description="Updated progress value.")
    deadline: date | None = None
    status: str | None = Field(default=None, description="'active', 'inactive', or 'completed'.")


class UpdateGoalOutput(BaseModel):
    goal_id: str
    name: str
    status: str


async def _run_update(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, UpdateGoalInput)
    goal = await goals_service.get_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        raise ValueError(f"goal '{params.goal_id}' not found")
    data = params.model_dump(mode="json", exclude_unset=True, exclude_none=True)
    data.pop("goal_id", None)
    if not data:
        raise ValueError("no fields to update")
    undo_params = {"goal_id": goal.id}
    for key in data:
        undo_params[key] = _jsonable(getattr(goal, key))
    updated = await goals_service.update_goal(context.db, goal, data)
    output = UpdateGoalOutput(goal_id=updated.id, name=updated.name, status=updated.status)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="goals.update", params=undo_params),
    )


update_goal_capability = Capability(
    name="goals.update",
    description=(
        "Update an existing goal's fields, such as its name, progress, status, "
        "or target. The write applies immediately and can be undone."
    ),
    input_schema=UpdateGoalInput,
    output_schema=UpdateGoalOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_update,
)


class DeleteGoalInput(BaseModel):
    goal_id: str = Field(description="Id of the goal to delete.")


class DeleteGoalOutput(BaseModel):
    goal_id: str
    name: str


async def _run_delete(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, DeleteGoalInput)
    goal = await goals_service.get_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        raise ValueError(f"goal '{params.goal_id}' not found")
    name = goal.name
    await goals_service.delete_goal(context.db, goal)
    output = DeleteGoalOutput(goal_id=params.goal_id, name=name)
    return CapabilityResult(output=output.model_dump())


delete_goal_capability = Capability(
    name="goals.delete",
    description=(
        "Permanently delete a goal. This is destructive and cannot be undone, "
        "so it always requires the user's confirmation."
    ),
    input_schema=DeleteGoalInput,
    output_schema=DeleteGoalOutput,
    permission_scope=PermissionScope.destructive,
    model_tier=ModelTier.fast,
    run=_run_delete,
)
