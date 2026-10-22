"""The coaching Capabilities: the day loop (#182).

The day-loop tools (``coaching.review_day``, ``coaching.disposition``,
``coaching.plan_vs_actual``) are routing-scoped: they are ordinary day questions
("close my day", "what did I miss yesterday") whose vocabulary is carried in
``route_tokens``. Their dates always come from ``CapabilityContext.today`` (the
ADR-0008 seam), never a server clock, so a turn that crosses local midnight stays
on one day.

``coaching.plan_vs_actual`` renders the ``coaching_plan_vs_actual`` Pane. The
other two return structured JSON only: the day loop's confirmation is the
coach's sentence, and the review is a list the conversation can read aloud.

A promise the user makes is an ordinary task, so the assistant creates it with
the ``tasks.*`` Capabilities; there is no separate commitment object to capture
or resolve.
"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    ViewReference,
    typed_runner,
)
from app.domains.coaching import dispositions
from app.domains.coaching import review as review_service
from app.domains.coaching.reasons import Reason

# --- the day loop (#182) -----------------------------------------------------

DispositionStatus = Literal["done", "moved", "dropped"]
DispositionRefType = Literal["time_block", "task"]


class ReviewDayInput(BaseModel):
    date: date_type | None = Field(
        default=None,
        description=(
            "Local date to review as YYYY-MM-DD. Defaults to the user's today. "
            "Use yesterday when the user asks what is left over."
        ),
    )


class DispositionView(BaseModel):
    """The stated outcome for one item, as stored."""

    status: str
    reason: str
    note: str | None


class DayItemView(BaseModel):
    ref_type: str
    ref_id: str
    title: str
    status: str
    minutes: int | None
    disposition: DispositionView | None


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


def _disposition_view(disposition) -> DispositionView | None:
    if disposition is None:
        return None
    return DispositionView(
        status=disposition.status, reason=disposition.reason, note=disposition.note
    )


def _item_view(item) -> DayItemView:
    return DayItemView(
        ref_type=item.ref_type,
        ref_id=item.ref_id,
        title=item.title,
        status=item.status,
        minutes=item.minutes,
        disposition=_disposition_view(item.disposition),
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
    items = await dispositions.list_day_items(context.db, context.user_id, day)
    unresolved = await dispositions.unresolved_day_items(context.db, context.user_id, day)
    report = await dispositions.plan_vs_actual(context.db, context.user_id, day)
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
        "tasks due that day, each with its disposition, plus planned minutes "
        "and calendar-away minutes. Use it whenever the user asks how a day "
        "actually went, to review yesterday, or asks what is still unfinished. "
        "Resolve each unresolved item with coaching.disposition — an item is never "
        "left silently carried over."
    ),
    input_schema=ReviewDayInput,
    output_schema=ReviewDayOutput,
    permission_scope=PermissionScope.read,
    run=_run_review_day,
    route_tokens=frozenset(
        {"day", "close", "closing", "disposition", "unfinished", "missed", "review"}
    ),
)


class DispositionInput(BaseModel):
    ref_type: DispositionRefType = Field(description="What is being resolved: time_block or task.")
    ref_id: str = Field(description="Id of the block or task from review_day.")
    status: DispositionStatus = Field(description="Outcome: done, moved or dropped.")
    reason: Reason | None = Field(
        default=None,
        description=(
            "Required for dropped; optional for moved (the reason says why it moved) and "
            "unnecessary for done. One of: no-cue, capacity, too-hard, unclear, avoidance, "
            "no-longer-matters, context-changed, replaced."
        ),
    )
    note: str | None = Field(default=None, description="Optional free-text note.")


class DispositionOutput(BaseModel):
    ref_type: str
    ref_id: str
    status: str
    reason: str | None
    note: str | None
    resolved_at: datetime


@typed_runner(DispositionInput)
async def _run_disposition(
    context: CapabilityContext, params: DispositionInput
) -> CapabilityResult:
    disposition = await dispositions.set_disposition(
        context.db,
        context.user_id,
        ref_type=params.ref_type,
        ref_id=params.ref_id,
        status=params.status,
        reason=params.reason,
        note=params.note,
    )
    output = DispositionOutput(
        ref_type=disposition.ref_type,
        ref_id=disposition.ref_id,
        status=disposition.status,
        reason=disposition.reason,
        note=disposition.note,
        resolved_at=disposition.resolved_at,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


disposition_capability = Capability(
    name="coaching.disposition",
    description=(
        "Resolve one day item with what happened: done, moved or dropped. Done completes "
        "the block or task; moved records that it went somewhere (the web surface owns the "
        "destination picker); dropped takes it off the plan and needs one of the eight "
        "reasons. Call it once per unresolved item the user accounts for; never invent a "
        "reason the user did not give."
    ),
    input_schema=DispositionInput,
    output_schema=DispositionOutput,
    permission_scope=PermissionScope.write,
    run=_run_disposition,
    route_tokens=frozenset(
        {"day", "close", "closing", "disposition", "unfinished", "missed", "drop", "move"}
    ),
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
    report = await dispositions.plan_vs_actual(context.db, context.user_id, day)
    output = _plan_vs_actual_view(report)
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            ViewReference(
                component_id="coaching_plan_vs_actual",
                title="Plan vs actual",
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
    route_tokens=frozenset(
        {"day", "planned", "actual", "away", "calendar", "plan", "missed", "disposition"}
    ),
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
    moved: int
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
                moved=draft.numbers.moved,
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
        "(planned/done/moved/dropped/open, never a score), 2 one pattern with its "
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
