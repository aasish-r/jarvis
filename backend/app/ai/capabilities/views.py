"""The generic `view.show` Capability.

One Capability renders every registered View Component by id + params, so the
catalog can grow without adding a Capability per view (ADR-0001).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    ViewReference,
    typed_runner,
)


@dataclass(frozen=True)
class ViewComponentAction:
    """One action a View Component may invoke, resolved to a Capability name.

    The action id is the frontend-facing name (e.g. ``"complete"``); the
    capability name is the trust-routed Capability the endpoint resolves.
    """

    capability: str
    label: str = ""


@dataclass(frozen=True)
class ViewComponentSpec:
    """A backend-side description of a View Component the frontend can render."""

    id: str
    title: str
    description: str
    actions: Mapping[str, ViewComponentAction] = field(default_factory=dict)


VIEW_COMPONENTS: tuple[ViewComponentSpec, ...] = (
    ViewComponentSpec(
        id="tasks.list",
        title="Task list",
        description="A list of the user's tasks with status and scheduling.",
        actions={
            "complete": ViewComponentAction("tasks.complete", "Complete"),
            "delete": ViewComponentAction("tasks.delete", "Delete"),
        },
    ),
    ViewComponentSpec(
        id="tasks.board",
        title="Task board",
        description="The user's tasks grouped into status columns.",
    ),
    ViewComponentSpec(
        id="tasks.backlog",
        title="Task backlog",
        description="Unscheduled and overdue tasks waiting to be planned.",
    ),
    ViewComponentSpec(
        id="tasks.today",
        title="Today's tasks",
        description="The tasks scheduled for the user's current day.",
    ),
    ViewComponentSpec(
        id="fitness.weight_trend",
        title="Weight trend",
        description="The user's weight over time, with a 7-day moving average.",
    ),
    ViewComponentSpec(
        id="fitness.deficit",
        title="Calorie deficit",
        description="The user's calorie deficit, including diet and activity contributions.",
    ),
    ViewComponentSpec(
        id="nutrition.log",
        title="Nutrition log",
        description="The user's meals for a day with calorie totals.",
    ),
    ViewComponentSpec(
        id="sleep.summary",
        title="Sleep",
        description="The user's recent sleep with quality and naps.",
    ),
    ViewComponentSpec(
        id="mental.mood",
        title="Mood",
        description="The user's recent mood and mental fitness sessions.",
    ),
    ViewComponentSpec(
        id="planner.dayPlan",
        title="Your day plan",
        description="A proposed day plan with accept/reject controls per block.",
    ),
    ViewComponentSpec(
        id="goals.list",
        title="Goal list",
        description="A list of the user's goals with status and progress.",
    ),
    ViewComponentSpec(
        id="guidelines.list",
        title="Guideline list",
        description="A list of the user's guidelines and when they apply.",
    ),
)

_VIEWS_BY_ID = {spec.id: spec for spec in VIEW_COMPONENTS}
_REGISTERED_IDS = ", ".join(spec.id for spec in VIEW_COMPONENTS)


def get_view_component_spec(component_id: str) -> ViewComponentSpec | None:
    """Resolve a registered View Component by id, for the pane-action endpoint."""
    return _VIEWS_BY_ID.get(component_id)


class ShowViewInput(BaseModel):
    component_id: str = Field(
        description=f"Registered View Component id. One of: {_REGISTERED_IDS}.",
    )
    title: str | None = Field(
        default=None, description="Optional title override for the View Reference."
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Typed payload passed to the View Component.",
    )


class ShowViewOutput(BaseModel):
    component_id: str
    title: str


@typed_runner(ShowViewInput)
async def _run(context: CapabilityContext, params: ShowViewInput) -> CapabilityResult:
    spec = _VIEWS_BY_ID.get(params.component_id)
    if spec is None:
        raise ValueError(
            f"View Component '{params.component_id}' is not registered. "
            f"Registered: {_REGISTERED_IDS}."
        )
    title = params.title or spec.title
    output = ShowViewOutput(component_id=spec.id, title=title)
    return CapabilityResult(
        output=output.model_dump(),
        views=[ViewReference(component_id=spec.id, title=title, params=params.params)],
    )


show_view_capability = Capability(
    name="view.show",
    description=(
        "Render a View Component in the side panel by id and typed params. "
        "Use this only when no domain tool already renders the view you need. "
        "Registered components: "
        f"{_REGISTERED_IDS}."
    ),
    input_schema=ShowViewInput,
    output_schema=ShowViewOutput,
    permission_scope=PermissionScope.read,
    run=_run,
    hidden=True,
)
