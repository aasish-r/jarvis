"""The generic `view.show` Capability.

One Capability renders every registered View Component by id + params, so the
catalog can grow without adding a Capability per view (ADR-0001).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityRegistry,
    CapabilityResult,
    PermissionScope,
    ViewReference,
    typed_runner,
)

ViewForm = Literal["pane", "workspace", "both"]
RenderableForm = Literal["pane", "workspace"]


@dataclass(frozen=True)
class ViewComponentAction:
    """One action a View Component may invoke, resolved to a Capability name.

    The action id is the frontend-facing name (e.g. ``"complete"``); the
    capability name is the trust-routed Capability the endpoint resolves.
    ``ambient`` writes are silent: the trust action and its undo are still
    recorded, but ``/actions/invoke`` appends no assistant marker message, so a
    board gesture never spams the Conversation.
    """

    capability: str
    label: str = ""
    ambient: bool = False


@dataclass(frozen=True)
class ViewComponentSpec:
    """A backend-side description of a View Component the frontend can render."""

    id: str
    title: str
    description: str
    form: ViewForm
    actions: Mapping[str, ViewComponentAction] = field(default_factory=dict)
    fill: bool = False
    """Whether the view owns the full Pane height.

    A ``fill`` view renders without the Panel Set's shared scroll wrapper and is
    responsible for its own scrolling (the whiteboard's canvas and mobile list
    are the first such views).
    """

    params_schema: type[BaseModel] | None = None
    """The typed payload this component's params must satisfy, when declared.

    ``render()`` validates every emission (and a ``view.show`` call's params)
    against it, so a renamed or missing required field fails at the render seam
    instead of rendering a Pane the web cannot read. ``None`` keeps the
    historical pass-through for a component that self-fetches its payload or is
    still hand-shaped.
    """


# --- Payload schemas ---------------------------------------------------------
#
# A View Component's params are its wire payload; the web interfaces under
# `frontend/src/viewComponents/` and `frontend/src/types/` are the other half of
# the contract. Only the required fields are declared and extra keys pass
# through untouched, so a payload may grow without breaking an older backend.
# These are the schemas for views whose existing emissions already conform; a
# view whose payload is still hand-shaped declares no schema and keeps the
# pass-through.


class TaskViewItem(BaseModel):
    """The identity every task row in a task view payload must carry."""

    model_config = ConfigDict(extra="allow")

    id: str
    title: str


class TaskListParams(BaseModel):
    """`tasks.list`, `tasks.backlog`, `tasks.today`: the task rows to render.

    ``tasks.today`` also carries the day (``date``). It is optional in the web
    payload, so it is not required here and passes through as an extra.
    """

    model_config = ConfigDict(extra="allow")

    tasks: list[TaskViewItem]


class TaskBoardParams(BaseModel):
    """`tasks.board`: the rows grouped into the board's status columns."""

    model_config = ConfigDict(extra="allow")

    board: dict[str, list[TaskViewItem]]


class TaskWhiteboardParams(BaseModel):
    """`tasks.whiteboard`: the board self-fetches its read, so no required params.

    The only documented key is an optional ``date``; it passes through as an
    extra like every other key.
    """

    model_config = ConfigDict(extra="allow")


class SuggestionReviewSuggestion(BaseModel):
    """The staged suggestion snapshot the `suggestions.review` Pane renders.

    Mirrors the ``SuggestionResponse`` wire shape (the suggestions domain owns
    the real schema); only the fields the Pane cannot render without are
    required, and ``created_at`` is an ISO string because the payload is
    persisted into ``messages.view_references`` JSON.
    """

    model_config = ConfigDict(extra="allow")

    id: str
    type: str
    body_text: str
    parsed_data: dict[str, Any]
    goal_id: str | None = None
    goal_name: str | None = None
    input_source_id: str | None = None
    confidence: float | None = None
    created_at: str | None = None


class SuggestionReviewParams(BaseModel):
    """`suggestions.review`: one suggestion, serialized as its API snapshot.

    The snapshot travels with the View Reference (there is no per-id suggestion
    read route), so the Pane renders from it and overlays the live pending list.
    """

    model_config = ConfigDict(extra="allow")

    suggestion: SuggestionReviewSuggestion


# The bulk actions every task View Component offers, declared once. A task view
# adds its single-task actions and spreads this in, so the five bulk ids and
# their Capability names cannot drift across the four components.
_BULK_TASK_ACTIONS: Mapping[str, ViewComponentAction] = {
    "bulk_complete": ViewComponentAction("tasks.bulk_complete", "Complete"),
    "bulk_update": ViewComponentAction("tasks.bulk_update", "Update"),
    "bulk_reschedule": ViewComponentAction("tasks.bulk_reschedule", "Reschedule"),
    "bulk_defer": ViewComponentAction("tasks.bulk_defer", "Defer"),
    "bulk_delete": ViewComponentAction("tasks.bulk_delete", "Delete"),
}


class FinanceWindowPayload(BaseModel):
    """The payday window a finance Pane states ("until 29 Nov")."""

    model_config = ConfigDict(extra="allow")

    start: str
    end: str


class FinanceOverviewComponentsPayload(BaseModel):
    """The itemised pieces behind Available; every subtraction is named."""

    model_config = ConfigDict(extra="allow")

    money_on_hand_minor: int
    card_dues_minor: int
    bills_due_minor: int
    planned_task_costs_minor: int
    buffer_minor: int


class FinanceOverviewParams(BaseModel):
    """`finance.overview`: the Available number and the components behind it."""

    model_config = ConfigDict(extra="allow")

    available_minor: int
    currency: str
    window: FinanceWindowPayload
    components: FinanceOverviewComponentsPayload


class FinanceTrendMonthPayload(BaseModel):
    month: str
    total_minor: int
    one_off_minor: int
    # The Recurring / Everyday split and the Probably spending estimate (#517);
    # optional so a View Reference persisted before them still validates.
    recurring_minor: int = 0
    everyday_minor: int | None = None
    probably_spending_minor: int = 0
    probably_spending_count: int = 0


class FinanceTrendHeadPayload(BaseModel):
    name: str
    total_minor: int
    one_off_minor: int = 0
    recurring_minor: int = 0


class FinanceTrendsParams(BaseModel):
    """`finance.trends`: monthly Recurring / Everyday / One-off totals and the split by Head."""

    model_config = ConfigDict(extra="allow")

    total: list[FinanceTrendMonthPayload]
    by_head: list[FinanceTrendHeadPayload]
    current_month_total_minor: int
    current_month_one_off_minor: int
    current_month_recurring_minor: int = 0
    current_month_everyday_minor: int | None = None
    current_month_probably_spending_minor: int = 0
    current_month_probably_spending_count: int = 0
    # What the chart was filtered by when the Assistant asked for a slice of the
    # Money page ("Dining, last 12 months"); null for the unfiltered chart.
    filter_label: str | None = None


class FinanceReviewTransaction(BaseModel):
    """The row a Money question is about (the ``TransactionResponse`` wire shape)."""

    model_config = ConfigDict(extra="allow")

    id: str
    amount_minor: int
    occurred_on: str
    status: str


class FinanceReviewParams(BaseModel):
    """`finance.review`: one Money question — the row, its evidence and answers.

    ``options`` are the row's stored ``review_options`` while it still waits
    (empty once ``answered``); the Pane taps one through the ``answer`` action.
    """

    model_config = ConfigDict(extra="allow")

    transaction: FinanceReviewTransaction
    options: list[dict[str, Any]]
    answered: bool


class FinanceRenewalBill(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    amount_minor: int


class FinanceRenewalParams(BaseModel):
    """`finance.renewal`: one Bill's "Worth renewing?" — its value and the four answers.

    ``options`` are the answers to tap while the prompt is open (empty once
    ``answered``); the Pane taps one through the ``answer`` action.
    """

    model_config = ConfigDict(extra="allow")

    bill: FinanceRenewalBill
    cycle: str
    options: list[dict[str, Any]]
    answered: bool


VIEW_COMPONENTS: tuple[ViewComponentSpec, ...] = (
    ViewComponentSpec(
        id="tasks.list",
        title="Task list",
        description="A list of the user's tasks with status and scheduling.",
        form="both",
        params_schema=TaskListParams,
        actions={
            "complete": ViewComponentAction("tasks.complete", "Complete"),
            "skip": ViewComponentAction("tasks.skip", "Skip"),
            "defer": ViewComponentAction("tasks.defer", "Defer"),
            "delete": ViewComponentAction("tasks.delete", "Delete"),
            **_BULK_TASK_ACTIONS,
        },
    ),
    ViewComponentSpec(
        id="tasks.board",
        title="Task board",
        description="The user's tasks grouped into status columns.",
        form="both",
        params_schema=TaskBoardParams,
        actions={
            "complete": ViewComponentAction("tasks.complete", "Complete"),
            "skip": ViewComponentAction("tasks.skip", "Skip"),
            "start": ViewComponentAction("tasks.start", "Start"),
            "defer": ViewComponentAction("tasks.defer", "Defer"),
            "reschedule": ViewComponentAction("tasks.reschedule", "Reschedule"),
            "update": ViewComponentAction("tasks.update", "Update"),
            "reorder": ViewComponentAction("tasks.reorder", "Reorder"),
            **_BULK_TASK_ACTIONS,
        },
    ),
    ViewComponentSpec(
        id="tasks.backlog",
        title="Task backlog",
        description="Unscheduled and overdue tasks waiting to be planned.",
        form="pane",
        params_schema=TaskListParams,
        actions={
            "complete": ViewComponentAction("tasks.complete", "Complete"),
            "skip": ViewComponentAction("tasks.skip", "Skip"),
            "defer": ViewComponentAction("tasks.defer", "Defer"),
            "reschedule": ViewComponentAction("tasks.reschedule", "Reschedule"),
            "reorder": ViewComponentAction("tasks.reorder", "Reorder"),
            **_BULK_TASK_ACTIONS,
        },
    ),
    ViewComponentSpec(
        id="tasks.today",
        title="Today's tasks",
        description="The tasks scheduled for the user's current day.",
        form="both",
        params_schema=TaskListParams,
        actions={
            "complete": ViewComponentAction("tasks.complete", "Complete"),
            "skip": ViewComponentAction("tasks.skip", "Skip"),
            "defer": ViewComponentAction("tasks.defer", "Defer"),
            "reschedule": ViewComponentAction("tasks.reschedule", "Reschedule"),
            "reorder": ViewComponentAction("tasks.reorder", "Reorder"),
            **_BULK_TASK_ACTIONS,
        },
    ),
    ViewComponentSpec(
        id="tasks.whiteboard",
        title="Whiteboard",
        description="The user's warm paper board: today, this week, someday and crossed off.",
        form="pane",
        fill=True,
        params_schema=TaskWhiteboardParams,
        actions={
            # Board gestures are ambient: they record their undo but leave no
            # assistant marker in the Conversation.
            "complete": ViewComponentAction("tasks.complete", "Complete", ambient=True),
            "capture": ViewComponentAction("tasks.create", "Add note", ambient=True),
            "board_update": ViewComponentAction("tasks.board_update", "Update board", ambient=True),
        },
    ),
    ViewComponentSpec(
        id="fitness.weight_trend",
        title="Weight trend",
        description="The user's weight over time, with a 7-day moving average.",
        form="both",
        actions={
            "log_weight": ViewComponentAction("fitness.log_weight", "Log weight"),
        },
    ),
    ViewComponentSpec(
        id="fitness.deficit",
        title="Calorie deficit",
        description="The user's calorie deficit, including diet and activity contributions.",
        form="both",
        actions={
            "log_workout": ViewComponentAction("fitness.log_workout", "Log workout"),
        },
    ),
    ViewComponentSpec(
        id="nutrition.log",
        title="Nutrition log",
        description="The user's meals for a day with calorie totals.",
        form="both",
        actions={
            "log_meal": ViewComponentAction("nutrition.log_meal", "Log meal"),
            "edit": ViewComponentAction("nutrition.update_log", "Edit meal"),
            "skip": ViewComponentAction("nutrition.skip_meal", "Skip meal"),
            "delete": ViewComponentAction("nutrition.delete_log", "Delete meal"),
        },
    ),
    ViewComponentSpec(
        id="sleep.summary",
        title="Sleep",
        description="The user's recent sleep with quality and naps.",
        form="both",
        actions={
            "log": ViewComponentAction("sleep.log", "Log sleep"),
        },
    ),
    ViewComponentSpec(
        id="planner.sessionResolution",
        title="Session check-in",
        description="Complete a focus session with ratings and an optional note.",
        form="pane",
        actions={
            "resolve": ViewComponentAction("planner.resolve_session", "Resolve session"),
        },
    ),
    ViewComponentSpec(
        id="planner.dayCalendar",
        title="Your day",
        description="A grid-only day calendar with completion and drag/resize controls.",
        form="pane",
        actions={
            "complete": ViewComponentAction("planner.complete_slot", "Complete"),
            "uncomplete": ViewComponentAction("planner.uncomplete_slot", "Mark as not done"),
            "update_slot": ViewComponentAction("planner.update_slot", "Update slot"),
            "delete_slot": ViewComponentAction("planner.delete_slot", "Delete slot"),
            "create_slot": ViewComponentAction("planner.create_slot", "Create slot"),
            "finish_focus": ViewComponentAction("planner.finish_focus", "End focus"),
        },
    ),
    ViewComponentSpec(
        id="goals.list",
        title="Goal list",
        description="A list of the user's goals with status and progress.",
        form="both",
        actions={
            "status": ViewComponentAction("goals.update", "Toggle status"),
            "delete": ViewComponentAction("goals.delete", "Delete"),
        },
    ),
    ViewComponentSpec(
        id="guidelines.list",
        title="Guideline list",
        description="A list of the user's guidelines and when they apply.",
        form="both",
        actions={
            "toggle": ViewComponentAction("guidelines.update", "Toggle strictness"),
            "archive": ViewComponentAction("guidelines.archive", "Archive"),
        },
    ),
    ViewComponentSpec(
        id="memory.list",
        title="What Jarvis knows",
        description=(
            "The durable facts Jarvis remembers about the user, grouped, with "
            "provenance and each recurring fact's next occurrence."
        ),
        form="both",
        actions={
            # Pane edits are ambient: they record the trust action and its undo
            # but leave no assistant marker in the Conversation.
            "edit": ViewComponentAction("memory.update", "Edit", ambient=True),
            "forget": ViewComponentAction("memory.forget", "Forget", ambient=True),
        },
    ),
    ViewComponentSpec(
        id="notes.list",
        title="Notes",
        description="The user's saved notes, ranked favourites first.",
        form="both",
    ),
    ViewComponentSpec(
        id="suggestions.review",
        title="Review suggestion",
        description=(
            "Review one staged bell suggestion: its parsed details with approve and dismiss."
        ),
        form="pane",
        params_schema=SuggestionReviewParams,
        # No actions: the Pane's approve/dismiss are the suggestions REST write,
        # not an action-allowlist Capability, and its direct edits use the
        # field-edit route. Keeping the spec action-free means no second approval
        # affordance.
    ),
    ViewComponentSpec(
        id="assistant.confirmation",
        title="Confirm action",
        description=(
            "The structured confirmation for a destructive Capability: approval "
            "executes the paused action and rejection discards it."
        ),
        form="pane",
    ),
    ViewComponentSpec(
        id="coaching.planVsActual",
        title="Plan vs actual",
        description=(
            "A day's planned minutes versus the minutes the calendar was busy inside "
            "them, with each item's own status and reason."
        ),
        form="pane",
        # Read-only: the reason picker lives on the block's own cancel gesture
        # (planner cancel endpoint), not in this Pane (ADR-0035).
    ),
    ViewComponentSpec(
        id="finance.overview",
        title="Available",
        description=(
            "The itemised amount left to spend before payday, with money on hand, "
            "card dues, bills due, planned task costs and the buffer."
        ),
        form="pane",
        params_schema=FinanceOverviewParams,
    ),
    ViewComponentSpec(
        id="finance.trends",
        title="Spending trends",
        description=(
            "Monthly spending split into Recurring, Everyday and One-off, with a "
            "probably-spending estimate on top and the split by Head; the same "
            "filters as the Money page."
        ),
        form="pane",
        params_schema=FinanceTrendsParams,
    ),
    ViewComponentSpec(
        id="finance.review",
        title="Needs a look",
        description=(
            "One Money question the owner opened from the bell or the Money feed: the "
            "payment, the email evidence behind it and the answers to tap."
        ),
        form="pane",
        params_schema=FinanceReviewParams,
        # Not ambient: a tap leaves the answer (with Undo) in the thread and the
        # Pane moves on to the next open question the capability renders.
        actions={"answer": ViewComponentAction("finance.answer_review", "Answer")},
    ),
    ViewComponentSpec(
        id="finance.renewal",
        title="Worth renewing?",
        description=(
            "One Bill about to renew, opened from the bell: what it cost, what it gave "
            "back and the answers to tap (keep, cancel, not now, don't raise again)."
        ),
        form="pane",
        params_schema=FinanceRenewalParams,
        # Not ambient: a tap leaves the answer (with Undo for cancel / never) in the thread.
        actions={"answer": ViewComponentAction("finance.answer_renewal", "Answer")},
    ),
)

_VIEWS_BY_ID = {spec.id: spec for spec in VIEW_COMPONENTS}
_REGISTERED_IDS = ", ".join(spec.id for spec in VIEW_COMPONENTS)


def render(
    component_id: str,
    *,
    params: dict[str, Any] | None = None,
    title: str | None = None,
) -> ViewReference:
    """Build a View Reference for a registered View Component.

    The id resolves through the registry, so the emitted title defaults to the
    spec's own and an unknown id fails loudly with the registered ids. ``title``
    is the escape hatch for the one dynamic-title case (a user-named note list).

    When the spec declares a ``params_schema``, the payload is validated against
    it before it is forwarded: a renamed or missing required field is a
    ``ValueError`` naming the component and the validation error, never a Pane
    that silently renders the wrong shape. A spec without a schema keeps the
    historical pass-through.
    """
    spec = _VIEWS_BY_ID.get(component_id)
    if spec is None:
        raise ValueError(
            f"View Component '{component_id}' is not registered. Registered: {_REGISTERED_IDS}."
        )
    payload = params if params is not None else {}
    if spec.params_schema is not None:
        try:
            spec.params_schema.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(
                f"View Component '{spec.id}' received an invalid payload: {exc}"
            ) from exc
    return ViewReference(
        component_id=spec.id,
        title=title if title is not None else spec.title,
        params=payload,
    )


def get_view_component_spec(component_id: str) -> ViewComponentSpec | None:
    """The spec for a registered View Component, or None when unknown."""
    return _VIEWS_BY_ID.get(component_id)


def views_by_form(form: RenderableForm) -> tuple[ViewComponentSpec, ...]:
    """Every spec that may render in the given form; a `both` spec always matches."""
    return tuple(spec for spec in VIEW_COMPONENTS if spec.form in (form, "both"))


def validate_view_components(registry: CapabilityRegistry) -> None:
    """Cross-check the view surface against the Capability registry (ADR-0012).

    Every View Component action names a Capability the endpoint resolves. Running
    this at import time turns a renamed or removed Capability into a loud failure
    instead of a dangling reference discovered at request time.
    """
    for spec in VIEW_COMPONENTS:
        for action_id, action in spec.actions.items():
            if registry.get(action.capability) is None:
                raise ValueError(
                    f"View Component {spec.id!r} action {action_id!r} references "
                    f"unregistered Capability {action.capability!r}"
                )


class ShowViewInput(BaseModel):
    component_id: str = Field(
        description=f"Registered View Component id. One of: {_REGISTERED_IDS}.",
    )
    title: str | None = Field(
        default=None, description="Optional title override for the View Reference."
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Typed payload passed to the View Component; validated against the "
            "component's declared payload schema."
        ),
    )


class ShowViewOutput(BaseModel):
    component_id: str
    title: str


@typed_runner(ShowViewInput)
async def _run(context: CapabilityContext, params: ShowViewInput) -> CapabilityResult:
    view = render(params.component_id, params=params.params, title=params.title or None)
    output = ShowViewOutput(component_id=view.component_id, title=view.title)
    return CapabilityResult(output=output.model_dump(), views=[view])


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
