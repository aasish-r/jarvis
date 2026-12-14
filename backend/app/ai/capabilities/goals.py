"""Capabilities over the goals domain.

Thin wrappers over `app.domains.goals.service`; no domain logic lives here. The
list Capability surfaces the `goals.list` View Component from real goal rows, and
the write Capabilities declare an ``UndoSpec`` so the Assistant can offer undo.
"""

from collections import defaultdict
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityPreview,
    CapabilityResult,
    ConfirmationItem,
    PermissionScope,
    UndoSpec,
    typed_previewer,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.ai.serialization import jsonable
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.goals import service as goals_service
from app.domains.goals.aggregation import count_live_commitments, list_goal_commitments
from app.domains.goals.schemas import GoalCommitment, GoalMeasure

LifeArea = Literal["work", "personal"]


class ListGoalsInput(BaseModel):
    status: str | None = Field(
        default=None,
        description="active, inactive, or completed.",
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
    measure: GoalMeasure | None = None
    deadline: date | None = None
    commitments: list[GoalCommitment] = Field(default_factory=list)


class ListGoalsOutput(BaseModel):
    goals: list[GoalSummary]


@typed_runner(ListGoalsInput)
async def _run_list(context: CapabilityContext, params: ListGoalsInput) -> CapabilityResult:
    goals = await goals_service.list_goals(context.db, context.user_id)
    if params.status is not None:
        goals = [goal for goal in goals if goal.status == params.status]

    # One batched read for every listed goal: the page and the Pane share this
    # payload, so a goal's week can never disagree between the two.
    today_d = await today_helper(context.db, context.user_id)
    week_start, week_end = week_span(today_d)
    commitments = await list_goal_commitments(
        context.db,
        context.user_id,
        [goal.id for goal in goals],
        week_start=week_start,
        week_end=week_end,
        today=today_d,
    )
    commitments_by_goal: dict[str, list[dict]] = defaultdict(list)
    for commitment in commitments:
        commitments_by_goal[commitment["goal_id"]].append(commitment)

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
            measure=goal.measure,
            deadline=goal.deadline,
            commitments=commitments_by_goal.get(goal.id, []),
        )
        for goal in goals
    ]
    payload = ListGoalsOutput(goals=summaries).model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            render(
                component_id="goals.list",
                params={"goals": payload["goals"]},
            )
        ],
    )


list_goals_capability = Capability(
    name="goals.list",
    memory_domain="planning",
    description=(
        "List goals with status, progress, and this week's habits "
        "(goal-linked repeating tasks: cadence, done/planned, per-day states)."
    ),
    input_schema=ListGoalsInput,
    output_schema=ListGoalsOutput,
    permission_scope=PermissionScope.read,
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
    parent_goal_id: str | None = Field(default=None, description="Optional parent goal id.")
    target_value: float | None = Field(default=None, description="Optional numeric target.")
    target_unit: str | None = Field(default=None, description="Unit for the target, e.g. 'km'.")
    measure: GoalMeasure | None = Field(default=None, description="What a health goal tracks.")
    deadline: date | None = Field(default=None, description="Optional target date.")


class CreateGoalOutput(BaseModel):
    goal_id: str
    name: str
    status: str


@typed_runner(CreateGoalInput)
async def _run_create(context: CapabilityContext, params: CreateGoalInput) -> CapabilityResult:
    data = params.model_dump(mode="json", exclude_none=True)
    goal = await goals_service.create_goal(context.db, context.user_id, data)
    output = CreateGoalOutput(goal_id=goal.id, name=goal.name, status=goal.status)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="goals.delete", params={"goal_id": goal.id}),
    )


create_goal_capability = Capability(
    name="goals.create",
    label="Add goal",
    description=(
        "Create a goal. Use when the user asks to add, set, or capture a goal. "
        "Applies immediately; undoable."
    ),
    input_schema=CreateGoalInput,
    output_schema=CreateGoalOutput,
    permission_scope=PermissionScope.write,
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
    measure: GoalMeasure | None = None
    current_value: float | None = Field(default=None, description="Updated progress value.")
    deadline: date | None = None
    status: Literal["active", "inactive", "completed"] | None = None


#: Fields where an explicit null means "clear it". Everything else is NOT NULL.
_NULLABLE = frozenset({"parent_goal_id", "target_value", "target_unit", "measure", "deadline"})
_EMPTY_TEXT_WHEN_CLEARED = frozenset({"description", "why"})
_CLEARABLE = _NULLABLE | _EMPTY_TEXT_WHEN_CLEARED


class UpdateGoalOutput(BaseModel):
    goal_id: str
    name: str
    status: str


@typed_runner(UpdateGoalInput)
async def _run_update(context: CapabilityContext, params: UpdateGoalInput) -> CapabilityResult:
    goal = await goals_service.get_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        raise ValueError(f"goal '{params.goal_id}' not found")
    data = params.model_dump(exclude_unset=True)
    data.pop("goal_id", None)
    # An explicit null clears a nullable field (and empties description/why);
    # NOT NULL fields ignore a null.
    for key in [k for k, v in data.items() if v is None and k not in _CLEARABLE]:
        del data[key]
    for key in _EMPTY_TEXT_WHEN_CLEARED:
        if key in data and data[key] is None:
            data[key] = ""
    if not data:
        raise ValueError("no fields to update")
    if "current_value" in data and (data.get("measure") or goal.measure):
        # A measured goal's progress is read from logged data (#555), and the
        # loaded value is the derived one, so it can't be set or undone by hand.
        raise ValueError("this goal's progress comes from logged data; log the data instead")
    undo_params = {"goal_id": goal.id}
    for key in data:
        undo_params[key] = jsonable(getattr(goal, key))  # None restores an empty field
    updated = await goals_service.update_goal(context.db, goal, data)
    output = UpdateGoalOutput(goal_id=updated.id, name=updated.name, status=updated.status)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="goals.update", params=undo_params),
    )


update_goal_capability = Capability(
    name="goals.update",
    label="Edit goal",
    description=(
        "Update a goal's name, progress, status, target, or other fields. "
        "Applies immediately; undoable."
    ),
    input_schema=UpdateGoalInput,
    output_schema=UpdateGoalOutput,
    permission_scope=PermissionScope.write,
    run=_run_update,
)


class DeleteGoalInput(BaseModel):
    goal_id: str = Field(description="Id of the goal to delete.")


class DeleteGoalOutput(BaseModel):
    goal_id: str
    name: str
    commitments_detached: int = 0


@typed_previewer(DeleteGoalInput)
async def _preview_delete(context: CapabilityContext, params: DeleteGoalInput) -> CapabilityPreview:
    goal = await goals_service.get_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        return CapabilityPreview(
            summary="That goal no longer exists, so there is nothing to delete.",
            stage=False,
        )
    commitments = await count_live_commitments(context.db, context.user_id, goal.id)
    if commitments:
        noun = "habit" if commitments == 1 else "habits"
        return CapabilityPreview(
            summary=(
                f"Delete '{goal.name}'? Its {commitments} {noun} will keep repeating "
                "as ordinary tasks until you undo the delete, which links them back."
            ),
            items=[ConfirmationItem(id=goal.id, label=goal.name)],
        )
    return CapabilityPreview(
        summary=f"Delete '{goal.name}'? You can undo this.",
        items=[ConfirmationItem(id=goal.id, label=goal.name)],
    )


@typed_runner(DeleteGoalInput)
async def _run_delete(context: CapabilityContext, params: DeleteGoalInput) -> CapabilityResult:
    goal = await goals_service.get_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        raise ValueError(f"goal '{params.goal_id}' not found")
    name = goal.name
    detached = await goals_service.delete_goal(context.db, goal)
    output = DeleteGoalOutput(goal_id=params.goal_id, name=name, commitments_detached=detached)
    # The delete is soft (#576): the goal's habits and progress notes keep their
    # goal_id, so restoring the goal re-links them with nothing more to record.
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="goals.restore_deleted", params={"goal_id": params.goal_id}),
    )


delete_goal_capability = Capability(
    name="goals.delete",
    label="Delete goal",
    description=("Delete a goal. Destructive: requires confirmation; undoable."),
    input_schema=DeleteGoalInput,
    output_schema=DeleteGoalOutput,
    permission_scope=PermissionScope.destructive,
    preview=_preview_delete,
    run=_run_delete,
)


class RestoreDeletedGoalInput(BaseModel):
    goal_id: str = Field(description="Id of the soft-deleted goal to restore.")


class RestoreDeletedGoalOutput(BaseModel):
    goal_id: str
    name: str


@typed_runner(RestoreDeletedGoalInput)
async def _run_restore_deleted(
    context: CapabilityContext, params: RestoreDeletedGoalInput
) -> CapabilityResult:
    goal = await goals_service.restore_goal(context.db, context.user_id, params.goal_id)
    if goal is None:
        raise ValueError(f"goal '{params.goal_id}' not found")
    output = RestoreDeletedGoalOutput(goal_id=goal.id, name=goal.name)
    return CapabilityResult(output=output.model_dump())


restore_deleted_goal_capability = Capability(
    name="goals.restore_deleted",
    description=(
        "Internal: restore a soft-deleted goal with its habits and progress notes. "
        "Used only to undo a delete and never called directly."
    ),
    input_schema=RestoreDeletedGoalInput,
    output_schema=RestoreDeletedGoalOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_deleted,
    hidden=True,
)
