"""The planning Capability.

`planner.plan_day` is a thin wrapper over the existing AI day-planner service:
it assembles the day's context through `compute_day`, runs `DayPlanner.generate`
(which does its own model reasoning and deterministic validation), and surfaces
the validated proposal as a `planner.dayPlan` View Component. The Assistant does
not duplicate any planning logic here.

Accepting a proposed block happens from that View Component and commits through
the normal slot-creation path (`/api/planner/slots`); this Capability never
writes a slot itself.
"""

from datetime import date as date_type
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    ViewReference,
    typed_runner,
)
from app.ai.day_planner import DayPlanner
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.time import today
from app.domains.planner.compute_day import compute_day
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.planner.schemas import MissedReason
from app.domains.planner.service import (
    create_session_feedback,
    get_session_feedback,
    get_slot,
    mark_session_done,
    mark_session_missed,
    update_session_feedback,
)

PLAN_DAY_COMPONENT_ID = "planner.dayPlan"
SESSION_RESOLUTION_COMPONENT_ID = "planner.sessionResolution"
SESSION_RESOLUTION_TITLE = "Session check-in"

_RESOLVABLE_STATUSES = ("planned", "done", "missed")
_RESOLVABLE_BLOCK_TYPES = ("focus", "task")


class PlanDayInput(BaseModel):
    date: str | None = Field(
        default=None,
        description="Day to plan as YYYY-MM-DD. Defaults to the user's today.",
    )
    planning_answer: str | None = Field(
        default=None,
        description=(
            "The user's answer to a tradeoff question the previous plan run asked, "
            "used to resolve which priority leads."
        ),
    )


class PlanDayOutput(BaseModel):
    date: str
    error: bool = False
    plan_summary: str | None = None
    block_count: int = 0
    skipped_count: int = 0
    attempts: int = 0
    question: dict | None = None
    violations: list[dict] = Field(default_factory=list)


def _get_planner_llm() -> LiteLLMClient:
    """The planner's own model client (its reasoning is separate from the turn)."""
    return LiteLLMClient(model=settings.planning_model, api_key=settings.llm_api_key)


def _task_titles(day_plan) -> dict[str, str]:
    """Map task ids to titles so the View Component can label proposed blocks."""
    titles = {task.id: task.title for task in day_plan.unscheduled_tasks}
    for block in day_plan.scheduled_blocks:
        for task in block.tasks or []:
            titles.setdefault(task.id, task.title)
    return titles


@typed_runner(PlanDayInput)
async def _run(context: CapabilityContext, params: PlanDayInput) -> CapabilityResult:
    if params.date is not None:
        try:
            day = date_type.fromisoformat(params.date)
        except ValueError as exc:
            raise ValueError("Invalid date format. Use YYYY-MM-DD.") from exc
    else:
        day = await today(context.db, context.user_id)

    day_plan = await compute_day(context.db, context.user_id, day)
    planner = DayPlanner(_get_planner_llm())
    result = await planner.generate(
        context.db,
        context.user_id,
        day_plan,
        planning_answer=params.planning_answer,
    )

    if result.get("error"):
        output = PlanDayOutput(
            date=day.isoformat(),
            error=True,
            attempts=result.get("attempts", 0),
            violations=result.get("violations", []),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))

    if result.get("question"):
        # The planner is waiting on a tradeoff choice; the Assistant asks it and
        # calls back with planning_answer, so there is no view to render yet.
        output = PlanDayOutput(
            date=day.isoformat(),
            question=result["question"],
            attempts=result.get("attempts", 0),
        )
        return CapabilityResult(output=output.model_dump(mode="json"))

    proposal = result["proposal"]
    output = PlanDayOutput(
        date=day.isoformat(),
        plan_summary=proposal.get("plan_summary"),
        block_count=len(proposal.get("blocks", [])),
        skipped_count=len(proposal.get("skipped_tasks", [])),
        attempts=result.get("attempts", 0),
    )
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            ViewReference(
                component_id=PLAN_DAY_COMPONENT_ID,
                title="Your day plan",
                params={
                    "date": day.isoformat(),
                    "proposal": proposal,
                    "task_titles": _task_titles(day_plan),
                    "soft_warnings": result.get("soft_warnings", []),
                },
            )
        ],
    )


plan_day_capability = Capability(
    name="planner.plan_day",
    description=(
        "Plan the user's day by scheduling their pending tasks into time blocks. "
        "Use this whenever the user asks to plan their day. It runs the planner's "
        "own reasoning and renders the proposed plan as a view the user can accept "
        "or reject block by block."
    ),
    input_schema=PlanDayInput,
    output_schema=PlanDayOutput,
    permission_scope=PermissionScope.read,
    run=_run,
)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def build_session_resolution_payload(
    block: TimeBlock, feedback: SessionFeedback | None
) -> dict[str, Any]:
    """The `planner.sessionResolution` payload.

    Shared by the notification seed and by the resolve action's refreshed view,
    so both render from the same block + feedback shape.
    """
    return {
        "block": {
            "id": block.id,
            "title": block.title,
            "starts_at": _iso(block.starts_at),
            "ends_at": _iso(block.ends_at),
            "block_type": block.block_type,
            "effort_category": block.effort_category,
            "life_area": block.life_area,
            "status": block.status,
            "notes": block.notes,
        },
        "feedback": (
            None
            if feedback is None
            else {
                "focus_rating": feedback.focus_rating,
                "work_rating": feedback.work_rating,
                "missed_reason": feedback.missed_reason,
                "note": feedback.note,
            }
        ),
    }


def session_resolution_view(block: TimeBlock, feedback: SessionFeedback | None) -> ViewReference:
    """The View Reference that puts the session-resolution Pane in the panel."""
    return ViewReference(
        component_id=SESSION_RESOLUTION_COMPONENT_ID,
        title=SESSION_RESOLUTION_TITLE,
        params=build_session_resolution_payload(block, feedback),
    )


class ResolveSessionInput(BaseModel):
    block_id: str = Field(description="Id of the slot/session to resolve.")
    outcome: Literal["done", "missed"] = Field(
        description="Whether the session was completed or missed."
    )
    focus_rating: int | None = Field(default=None, ge=1, le=5)
    work_rating: int | None = Field(default=None, ge=1, le=5)
    missed_reason: MissedReason | None = None
    note: str | None = Field(default=None, max_length=4000)


class ResolveSessionOutput(BaseModel):
    block_id: str
    outcome: str
    summary: str


@typed_runner(ResolveSessionInput)
async def _run_resolve_session(
    context: CapabilityContext, params: ResolveSessionInput
) -> CapabilityResult:
    block = await get_slot(context.db, context.user_id, params.block_id)
    if block is None:
        raise ValueError(f"Session '{params.block_id}' was not found.")
    if block.block_type not in _RESOLVABLE_BLOCK_TYPES:
        raise ValueError(f"Session resolution is not available for {block.block_type} blocks.")
    if block.status not in _RESOLVABLE_STATUSES:
        raise ValueError(f"Session is {block.status} and can no longer be resolved.")

    if block.status == "planned":
        if params.outcome == "done":
            await mark_session_done(context.db, context.user_id, block)
        else:
            await mark_session_missed(context.db, context.user_id, block)

    existing = await get_session_feedback(context.db, context.user_id, block.id)
    if existing is not None:
        feedback = await update_session_feedback(
            context.db,
            block,
            existing,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            missed_reason=params.missed_reason,
            note=params.note,
        )
    else:
        feedback = await create_session_feedback(
            context.db,
            context.user_id,
            block,
            focus_rating=params.focus_rating,
            work_rating=params.work_rating,
            missed_reason=params.missed_reason,
            note=params.note,
        )

    summary = f"Resolved '{block.title}' as {block.status}."
    output = ResolveSessionOutput(block_id=block.id, outcome=block.status, summary=summary)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[session_resolution_view(block, feedback)],
    )


resolve_session_capability = Capability(
    name="planner.resolve_session",
    description=(
        "Resolve a focus or task session from its check-in: mark it done or missed, "
        "with ratings, a missed reason, and an optional note. The write applies "
        "immediately and refreshes the session-resolution Pane. Invoked by the "
        "session-resolution View Component rather than the model."
    ),
    input_schema=ResolveSessionInput,
    output_schema=ResolveSessionOutput,
    permission_scope=PermissionScope.write,
    run=_run_resolve_session,
    hidden=True,
)
