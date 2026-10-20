"""The coaching Capabilities: the commitments, and the day loop (#182).

``coaching.commit`` and ``coaching.resolve`` are ``always_available=True``
(design record §12 B3). "I'll run Tuesday and Thursday" routes to the fitness
namespace via "run" and drops "I'll", so a routing-scoped coaching tool would be
absent on the most natural phrasing; the coach's own capture/resolve tools must
survive per-turn namespace subsetting.

The day-loop tools (``coaching.review_day``, ``coaching.disposition``,
``coaching.plan_vs_actual``) are routing-scoped instead: they are ordinary day
questions ("close my day", "what did I miss yesterday") whose vocabulary is
carried in ``route_tokens``, and none of them writes a promise. Their dates
always come from ``CapabilityContext.today`` (the ADR-0008 seam), never a server
clock, so a turn that crosses local midnight stays on one day.

``coaching.plan_vs_actual`` renders the ``coaching_plan_vs_actual`` Pane. The
other two return structured JSON only: the day loop's confirmation is the
coach's sentence, and the review is a list the conversation can read aloud.

``coaching.calibration`` (#193) is the diagnostic read of the coach's own error
— planned versus measured task duration, and stated confidence versus outcome.
It returns honest numbers with their sample sizes and no score, target or
kept-rate; the model words it, the server never grades the user.
"""

from __future__ import annotations

from datetime import date, datetime
from datetime import date as date_type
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
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching import dispositions
from app.domains.coaching.calibration import (
    CalibrationReadout,
    confidence_calibration,
    task_duration_forecast,
)
from app.domains.coaching.reasons import CommitmentReason

CommitRefType = Literal["task", "slot", "series", "goal"]


class CommitInput(BaseModel):
    what: str = Field(
        min_length=1,
        max_length=2000,
        description="The promise in the user's own words, e.g. 'run twice this week'.",
    )
    ref_type: CommitRefType | None = Field(
        default=None,
        description="Optional typed thing the promise hangs off: task, slot, series or goal.",
    )
    ref_id: str | None = Field(default=None, description="Id of the linked record.")
    due_at: date | None = Field(
        default=None, description="Optional local date the promise should be true."
    )
    check_back_at: date | None = Field(
        default=None,
        description=(
            "Optional local date the coach may first ask about it. Defaults to the day "
            "after due_at, or tomorrow when the promise has no date."
        ),
    )
    confidence: int | None = Field(
        default=None, ge=1, le=5, description="Optional 1-5, only if the user stated it."
    )
    note: str | None = Field(default=None, description="Optional free-text note.")


class CommitOutput(BaseModel):
    commitment_id: str
    status: str
    due_at: date | None
    check_back_at: date


@typed_runner(CommitInput)
async def _run_commit(context: CapabilityContext, params: CommitInput) -> CapabilityResult:
    commitment = await commitments_service.create_commitment(
        context.db,
        context.user_id,
        what=params.what,
        origin="conversation",
        ref_type=params.ref_type,
        ref_id=params.ref_id,
        due_at=params.due_at,
        check_back_at=params.check_back_at,
        confidence=params.confidence,
        note=params.note,
        source_message_id=context.message_id,
        today=context.today,
    )
    output = CommitOutput(
        commitment_id=commitment.id,
        status=commitment.status,
        due_at=commitment.due_at,
        check_back_at=commitment.check_back_at,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


commit_capability = Capability(
    name="coaching.commit",
    description=(
        "Store a promise the user made about the future, in their own words. Call it "
        'as soon as the user commits to something ("I\'ll run Tuesday and Thursday"), '
        "whether or not it is also scheduled; pass ref_type/ref_id when the promise "
        "hangs off a task, slot, series or goal. Do not call it for a passing wish."
    ),
    input_schema=CommitInput,
    output_schema=CommitOutput,
    permission_scope=PermissionScope.write,
    run=_run_commit,
    always_available=True,
)


class ResolveInput(BaseModel):
    commitment_id: str = Field(description="Id of the commitment to resolve.")
    status: Literal["kept", "moved", "dropped"] = Field(
        description="Terminal status: kept, moved or dropped."
    )
    reason: CommitmentReason | None = Field(
        default=None,
        description=(
            "Required unless the promise was kept. One of: no-cue, capacity, too-hard, "
            "unclear, avoidance, no-longer-matters, context-changed, replaced."
        ),
    )
    note: str | None = Field(default=None, description="Optional free-text note.")
    replaced_by: str | None = Field(
        default=None, description="Optional id of the commitment that replaced this one."
    )


class ResolveOutput(BaseModel):
    commitment_id: str
    status: str
    reason: str | None


@typed_runner(ResolveInput)
async def _run_resolve(context: CapabilityContext, params: ResolveInput) -> CapabilityResult:
    commitment = await commitments_service.resolve_commitment(
        context.db,
        context.user_id,
        params.commitment_id,
        status=params.status,
        reason=params.reason,
        note=params.note,
        replaced_by=params.replaced_by,
    )
    output = ResolveOutput(
        commitment_id=commitment.id,
        status=commitment.status,
        reason=commitment.reason,
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


resolve_capability = Capability(
    name="coaching.resolve",
    description=(
        "Close a promise the coach is tracking, with what happened: kept, or moved/"
        "dropped plus the reason. A promise is never left silently lapsed. Use the "
        "user's own reason; the reason selects the next coaching move."
    ),
    input_schema=ResolveInput,
    output_schema=ResolveOutput,
    permission_scope=PermissionScope.write,
    run=_run_resolve,
    always_available=True,
)


# --- the day loop (#182) -----------------------------------------------------

DispositionStatus = Literal["done", "moved", "dropped"]
DispositionRefType = Literal["time_block", "task", "commitment"]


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
        "Review a day's plan and how it ended: the focus/task blocks, scheduled tasks "
        "and promises due that day, each with its disposition, plus planned minutes "
        "and calendar-away minutes. Use it whenever the user asks to close the day, "
        "review yesterday, or asks what is still unfinished. Resolve each unresolved "
        "item with coaching.disposition — an item is never left silently carried over."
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
    ref_type: DispositionRefType = Field(
        description="What is being resolved: time_block, task or commitment."
    )
    ref_id: str = Field(description="Id of the block, task or commitment from review_day.")
    status: DispositionStatus = Field(description="Outcome: done, moved or dropped.")
    reason: CommitmentReason = Field(
        description=(
            "Required for every outcome. One of: no-cue, capacity, too-hard, unclear, "
            "avoidance, no-longer-matters, context-changed, replaced."
        )
    )
    note: str | None = Field(default=None, description="Optional free-text note.")


class DispositionOutput(BaseModel):
    ref_type: str
    ref_id: str
    status: str
    reason: str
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
        "Resolve one day item with what happened and why: done, moved or dropped, plus "
        "one of the eight reasons. Call it once per unresolved item the user accounts "
        "for; never invent a reason the user did not give. Done also completes the "
        "block/task/promise; moved or dropped closes the promise."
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


# --- calibration (#193) -------------------------------------------------------


class CalibrationInput(BaseModel):
    since: date_type | None = Field(
        default=None,
        description=(
            "Optional earliest local completion date (YYYY-MM-DD) for the task-duration "
            "forecast. Omit to read every completed task."
        ),
    )


class CalibrationForecastView(BaseModel):
    """One forecast's error with its sample size and the exact wrongness rule."""

    forecast: str
    sample_size: int
    median_actual_over_planned: float | None
    wrong_count: int
    definition: str


class CalibrationOutput(BaseModel):
    task_duration: CalibrationForecastView
    confidence: CalibrationForecastView


def _calibration_view(readout: CalibrationReadout) -> CalibrationForecastView:
    return CalibrationForecastView(
        forecast=readout.forecast,
        sample_size=readout.sample_size,
        median_actual_over_planned=readout.median_actual_over_planned,
        wrong_count=readout.wrong_count,
        definition=readout.definition,
    )


@typed_runner(CalibrationInput)
async def _run_calibration(
    context: CapabilityContext, params: CalibrationInput
) -> CapabilityResult:
    duration = await task_duration_forecast(context.db, context.user_id, since=params.since)
    confidence = await confidence_calibration(context.db, context.user_id)
    output = CalibrationOutput(
        task_duration=_calibration_view(duration),
        confidence=_calibration_view(confidence),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


calibration_capability = Capability(
    name="coaching.calibration",
    description=(
        "Report the coach's own forecast error, not a grade: planned versus measured "
        "task duration (median actual/planned, with the >50% wrongness rule) and stated "
        "confidence versus whether the promise was kept. Every number carries its "
        "sample size, and an empty readout means no data. There is no score, target or "
        "kept-rate — say the numbers and the sample size, never an accuracy percentage "
        "or a streak. Use it when the user asks how good the estimates are."
    ),
    input_schema=CalibrationInput,
    output_schema=CalibrationOutput,
    permission_scope=PermissionScope.read,
    run=_run_calibration,
    route_tokens=frozenset({"calibration", "forecast", "estimate", "accuracy"}),
)
