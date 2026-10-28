"""Read Capability over the Progress domain (T3/#302).

Progress owns a read-only transformation-calendar aggregation; the Assistant had
no summary of it, so "how did this week go?" failed. This Capability answers over
one Monday-anchored local week (default: the current week) by delegating to the
domain's ``build_week_summary`` — counts, goal/habit movement and the quiet-week
line — and renders prose. It writes nothing and emits no View Component.
"""

from __future__ import annotations

from datetime import date as DateType

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.progress import service as progress_service


class ProgressSummaryInput(BaseModel):
    week_start: DateType | None = Field(
        default=None,
        description="Any local date in the week; anchored to its Monday. Defaults to this week.",
    )
    goal_id: str | None = Field(
        default=None,
        description="Goal to summarise; defaults to the selected active goal.",
    )


class ProgressHabitRead(BaseModel):
    title: str
    planned: int
    done: int


class ProgressWeekRead(BaseModel):
    week_start: DateType
    week_end: DateType
    goal_id: str | None = None
    goal_name: str | None = None
    days_with_proof: int
    multi_front_days: int
    recovery_days: int
    protected_focus_minutes: int
    done_items: int
    planned_items: int
    quiet_week: bool
    wins: list[str]
    habits: list[ProgressHabitRead]
    text: str


def _week_text(summary: progress_service.ProgressWeekSummary) -> str:
    if summary.goal_name is None:
        return (
            "No active goal, so there is no week to summarise yet. "
            "Create or reactivate a goal first."
        )
    lines = [
        f"Week of {summary.week_start.isoformat()} to {summary.week_end.isoformat()} "
        f"for {summary.goal_name}:",
        "",
        f"Showed up with proof on {summary.days_with_proof} "
        f"day{'s' if summary.days_with_proof != 1 else ''}.",
    ]
    if summary.habits:
        lines.append(
            f"Habits: {summary.done_items} of {summary.planned_items} planned "
            f"completions done this week."
        )
    if summary.wins:
        lines.append("Wins: " + "; ".join(summary.wins) + ".")
    if summary.recovery_days:
        lines.append(f"Recovery days: {summary.recovery_days}.")
    if summary.quiet_week:
        lines.append("It was a quiet week — a quiet week is still a week.")
    return "\n".join(lines)


@typed_runner(ProgressSummaryInput)
async def _run_summary(
    context: CapabilityContext, params: ProgressSummaryInput
) -> CapabilityResult:
    summary = await progress_service.build_week_summary(
        context.db,
        context.user_id,
        week_start=params.week_start,
        goal_id=params.goal_id,
        today=context.today,
    )
    output = ProgressWeekRead(
        week_start=summary.week_start,
        week_end=summary.week_end,
        goal_id=summary.goal_id,
        goal_name=summary.goal_name,
        days_with_proof=summary.days_with_proof,
        multi_front_days=summary.multi_front_days,
        recovery_days=summary.recovery_days,
        protected_focus_minutes=summary.protected_focus_minutes,
        done_items=summary.done_items,
        planned_items=summary.planned_items,
        quiet_week=summary.quiet_week,
        wins=summary.wins,
        habits=[
            ProgressHabitRead(title=habit.title, planned=habit.planned, done=habit.done)
            for habit in summary.habits
        ],
        text=_week_text(summary),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


progress_summary_capability = Capability(
    name="progress.summary",
    description=(
        "Read the Progress week for the selected goal (defaults to the current "
        "Monday-anchored week): proof days, done/planned habits, wins, recovery, "
        "and the quiet-week state. Read-only."
    ),
    input_schema=ProgressSummaryInput,
    output_schema=ProgressWeekRead,
    permission_scope=PermissionScope.read,
    run=_run_summary,
)
