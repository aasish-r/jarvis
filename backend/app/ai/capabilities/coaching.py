"""The coaching Capabilities: the day loop (#182).

The day-loop tools (``coaching.review_day``, ``coaching.plan_vs_actual``) are
routing-scoped: they are ordinary day questions ("close my day", "what did I
miss yesterday") whose vocabulary is carried in ``route_tokens``. Their dates
always come from ``CapabilityContext.today`` (the ADR-0008 seam), never a server
clock, so a turn that crosses local midnight stays on one day.

Since ADR-0035 there is no ``coaching.disposition`` capability: a day item's
outcome and reason live on the item, written by the planner/tasks tools
(``planner.complete_slot``, ``planner.delete_slot``, ``tasks.*``) the Assistant
already has.

``coaching.plan_vs_actual`` renders the ``coaching.planVsActual`` Pane; the
others return structured JSON only, so the conversation can read them aloud.

A promise the user makes is an ordinary task, so the assistant creates it with
the ``tasks.*`` Capabilities; there is no separate commitment object to capture
or resolve.
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.ai.capabilities.views import render
from app.domains.coaching import day_items as day_items_service
from app.domains.coaching import review as review_service

# --- the day loop (#182) -----------------------------------------------------


class ReviewDayInput(BaseModel):
    date: date_type | None = Field(
        default=None,
        description=(
            "Local date to review as YYYY-MM-DD. Defaults to the user's today. "
            "Use yesterday when the user asks what is left over."
        ),
    )


class DayItemView(BaseModel):
    """One day item with its own outcome and reason (ADR-0035)."""

    ref_type: str
    ref_id: str
    title: str
    status: str
    minutes: int | None
    reason: str | None


class PlanVsActualView(BaseModel):
    """Planned time and calendar-away time — never an attention claim."""

    date: date_type
    planned_minutes: int
    away_minutes: int
    away_of_planned_label: str
    planned_items: int
    done_items: int
    unresolved_items: int


class ReviewDayOutput(BaseModel):
    date: date_type
    items: list[DayItemView]
    unresolved_count: int
    plan_vs_actual: PlanVsActualView


def _item_view(item) -> DayItemView:
    return DayItemView(
        ref_type=item.ref_type,
        ref_id=item.ref_id,
        title=item.title,
        status=item.status,
        minutes=item.minutes,
        reason=item.reason,
    )


def _plan_vs_actual_view(report) -> PlanVsActualView:
    return PlanVsActualView(
        date=report.day,
        planned_minutes=report.planned_minutes,
        away_minutes=report.away_minutes,
        away_of_planned_label=report.away_of_planned_label,
        planned_items=report.planned_items,
        done_items=report.done_items,
        unresolved_items=report.unresolved_items,
    )


@typed_runner(ReviewDayInput)
async def _run_review_day(context: CapabilityContext, params: ReviewDayInput) -> CapabilityResult:
    day = params.date or context.today
    items = await day_items_service.list_day_items(context.db, context.user_id, day)
    unresolved = await day_items_service.unresolved_day_items(context.db, context.user_id, day)
    report = await day_items_service.plan_vs_actual(context.db, context.user_id, day)
    output = ReviewDayOutput(
        date=day,
        items=[_item_view(item) for item in items],
        unresolved_count=len(unresolved),
        plan_vs_actual=_plan_vs_actual_view(report),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


review_day_capability = Capability(
    name="coaching.review_day",
    description=(
        "Review a day's plan and how it ended: the focus/task blocks and scheduled "
        "tasks due that day, each with its own status and reason, plus planned "
        "minutes and calendar-away minutes. Use it whenever the user asks how a "
        "day actually went, to review yesterday, or asks what is still "
        "unfinished. Resolve an unfinished item with the planner/tasks tools the "
        "Assistant already has — an item is never left silently carried over."
    ),
    input_schema=ReviewDayInput,
    output_schema=ReviewDayOutput,
    permission_scope=PermissionScope.read,
    run=_run_review_day,
    route_tokens=frozenset({"day", "close", "closing", "unfinished", "review", "dropped"}),
)


class PlanVsActualInput(BaseModel):
    date: date_type | None = Field(
        default=None,
        description="Local date as YYYY-MM-DD. Defaults to the user's today.",
    )


@typed_runner(PlanVsActualInput)
async def _run_plan_vs_actual(
    context: CapabilityContext, params: PlanVsActualInput
) -> CapabilityResult:
    day = params.date or context.today
    report = await day_items_service.plan_vs_actual(context.db, context.user_id, day)
    output = _plan_vs_actual_view(report)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            render(
                component_id="coaching.planVsActual",
                params={"date": day.isoformat()},
            )
        ],
    )


plan_vs_actual_capability = Capability(
    name="coaching.plan_vs_actual",
    description=(
        "Show how much of a day was planned versus how much of that planned time the "
        "calendar was busy. This is time arithmetic, not attention: say 'away 22 of 45' "
        "and never claim focus, productivity or distraction. Renders the plan-vs-actual "
        "pane."
    ),
    input_schema=PlanVsActualInput,
    output_schema=PlanVsActualView,
    permission_scope=PermissionScope.read,
    run=_run_plan_vs_actual,
    route_tokens=frozenset({"day", "planned", "actual", "away", "calendar", "plan"}),
)


# --- the weekly review (#188) ------------------------------------------------

NEXT_REVIEW_STEP: dict[int, str] = {
    1: "The numbers are counts, not a score — read them out, then confirm step 2.",
    2: "State the one pattern with its sample size, then ask for the one change.",
    3: "Ask what one thing they want to change next week.",
    4: (
        "Ask for the smallest behaviour, its anchor, its bad-day minimum and its "
        "if–then. Step 4 sets the series and the behaviour contract."
    ),
    5: "The week is set. The coach asks about this behaviour next week.",
}


class ReviewAdvance(BaseModel):
    """One answered step. The server validates the order."""

    step: int = Field(ge=1, le=4, description="The step being answered: 1-4.")
    answer: dict[str, object] = Field(
        default_factory=dict,
        description=(
            "Step answers. Step 3: {change}. Step 4: {text, anchor, "
            "bad_day_minimum, if_then, confidence?}. Steps 1-2 need no answer."
        ),
    )


class ReviewWeekInput(BaseModel):
    week_start: date_type | None = Field(
        default=None,
        description=(
            "Monday of the completed week to review as YYYY-MM-DD. Defaults to the "
            "most recently completed user-local week."
        ),
    )
    advance: ReviewAdvance | None = Field(
        default=None,
        description=(
            "Optional: answer the current step and move the review one step forward. "
            "Omit to read the current draft."
        ),
    )


class ReviewNumbersView(BaseModel):
    planned: int
    done: int
    dropped: int
    open: int


class ReviewPatternView(BaseModel):
    statement: str
    sample_size: int


class ReviewBehaviourView(BaseModel):
    text: str
    anchor: str
    bad_day_minimum: str
    if_then: str
    series_id: str | None


class ReviewWeekOutput(BaseModel):
    id: str | None
    week_start: date_type
    week_end: date_type
    step: int
    numbers: ReviewNumbersView | None
    pattern: ReviewPatternView | None
    change: str | None
    behaviour: ReviewBehaviourView | None
    as_of: datetime
    next_step: str


def _review_view(draft: review_service.WeeklyReviewDraft) -> ReviewWeekOutput:
    """Project the draft onto the assistant's view, adding the next move."""
    return ReviewWeekOutput(
        id=draft.id,
        week_start=draft.week_start,
        week_end=draft.week_end,
        step=draft.step,
        numbers=(
            ReviewNumbersView(
                planned=draft.numbers.planned,
                done=draft.numbers.done,
                dropped=draft.numbers.dropped,
                open=draft.numbers.open,
            )
            if draft.numbers is not None
            else None
        ),
        pattern=(
            ReviewPatternView(
                statement=draft.pattern.statement,
                sample_size=draft.pattern.sample_size,
            )
            if draft.pattern is not None
            else None
        ),
        change=draft.change,
        behaviour=(
            ReviewBehaviourView(
                text=draft.behaviour.text,
                anchor=draft.behaviour.anchor,
                bad_day_minimum=draft.behaviour.bad_day_minimum,
                if_then=draft.behaviour.if_then,
                series_id=draft.behaviour.series_id,
            )
            if draft.behaviour is not None
            else None
        ),
        as_of=draft.as_of,
        next_step=NEXT_REVIEW_STEP.get(draft.step, NEXT_REVIEW_STEP[5]),
    )


@typed_runner(ReviewWeekInput)
async def _run_review_week(context: CapabilityContext, params: ReviewWeekInput) -> CapabilityResult:
    draft = await review_service.current_review(
        context.db, context.user_id, week_start=params.week_start
    )
    if params.advance is not None:
        draft = await review_service.answer_step(
            context.db,
            context.user_id,
            draft.week_start,
            params.advance.step,
            params.advance.answer,
        )
    return CapabilityResult(output=_review_view(draft).model_dump(mode="json"))


review_week_capability = Capability(
    name="coaching.review_week",
    description=(
        "Run the weekly review: four steps and no more — 1 the week's numbers "
        "(planned/done/dropped/open, never a score), 2 one pattern with its "
        "sample size, 3 exactly one change, 4 next week's behaviour (the behaviour, "
        "its anchor, its bad-day minimum and its if–then). "
        "Call it to read the current draft; pass advance to answer the current step. "
        "Step 5 means complete. Never invent a pattern or a behaviour the user did "
        "not give."
    ),
    input_schema=ReviewWeekInput,
    output_schema=ReviewWeekOutput,
    permission_scope=PermissionScope.write,
    run=_run_review_week,
    route_tokens=frozenset({"week", "review", "weekly", "woop", "behaviour", "anchor"}),
)
