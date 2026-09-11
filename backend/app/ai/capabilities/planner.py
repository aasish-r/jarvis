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

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    ViewReference,
)
from app.ai.day_planner import DayPlanner
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.core.time import today
from app.domains.planner.compute_day import compute_day

PLAN_DAY_COMPONENT_ID = "planner.dayPlan"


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


async def _run(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, PlanDayInput)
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
    model_tier=ModelTier.capable,
    run=_run,
)
