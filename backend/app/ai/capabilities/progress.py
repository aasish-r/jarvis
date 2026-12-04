"""Read Capability over the Progress domain (T3/#302, reshaped by #554).

Answers "how did this week go?" over one Monday-anchored local week (default:
the current week) by delegating to the domain's ``build_week_summary`` — days
with something done, habit completions, the week's Done items and progress
notes, and the quiet-week line — and renders prose. It mirrors the Goals page's
History, writes nothing and emits no View Component.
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


class ProgressDoneRead(BaseModel):
    date: DateType
    kind: str
    title: str
    goal_name: str


class ProgressNoteRead(BaseModel):
    date: DateType
    goal_name: str
    note: str
    sentiment: int


class ProgressWeekRead(BaseModel):
    week_start: DateType
    week_end: DateType
    goal_id: str | None = None
    goal_name: str | None = None
    days_with_done: int
    habits_done: int
    habits_planned: int
    quiet_week: bool
    done: list[ProgressDoneRead]
    notes: list[ProgressNoteRead]
    habits: list[ProgressHabitRead]
    text: str


def _week_text(summary: progress_service.ProgressWeekSummary) -> str:
    if summary.goal_name is None:
        return "No goal, so there is no week to summarise yet. Create or reactivate a goal first."
    days = summary.days_with_done
    lines = [
        f"Week of {summary.week_start.isoformat()} to {summary.week_end.isoformat()} "
        f"for {summary.goal_name}:",
        "",
        f"Something done on {days} day{'s' if days != 1 else ''}.",
    ]
    if summary.habits:
        lines.append(
            f"Habits: {summary.habits_done} of {summary.habits_planned} planned "
            f"completions done this week."
        )
    if summary.done:
        lines.append(
            "Done: "
            + "; ".join(
                f"{item.title} ({item.kind}, {item.goal_name}, {item.date.isoformat()})"
                for item in summary.done
            )
            + "."
        )
    if summary.notes:
        lines.append(
            "Progress notes: "
            + "; ".join(
                f"{note.date.isoformat()} {note.goal_name}: {note.note}" for note in summary.notes
            )
            + "."
        )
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
        days_with_done=summary.days_with_done,
        habits_done=summary.habits_done,
        habits_planned=summary.habits_planned,
        quiet_week=summary.quiet_week,
        done=[
            ProgressDoneRead(
                date=item.date, kind=item.kind, title=item.title, goal_name=item.goal_name
            )
            for item in summary.done
        ],
        notes=[
            ProgressNoteRead(
                date=note.date,
                goal_name=note.goal_name,
                note=note.note,
                sentiment=note.sentiment,
            )
            for note in summary.notes
        ],
        habits=[
            ProgressHabitRead(title=habit.title, planned=habit.planned, done=habit.done)
            for habit in summary.habits
        ],
        text=_week_text(summary),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


progress_summary_capability = Capability(
    name="progress.summary",
    # The answer is this read's prose, not a write: its figures are not claims.
    reports=True,
    description=(
        "Read how a week went for a goal (defaults to the current Monday-anchored "
        "week), as the Goals page's History shows it: days with something done, "
        "habit completions done of planned, the week's Done items (habits and "
        "tasks) and the week's progress notes, sub-goals rolled in. Read-only."
    ),
    input_schema=ProgressSummaryInput,
    output_schema=ProgressWeekRead,
    permission_scope=PermissionScope.read,
    run=_run_summary,
)
