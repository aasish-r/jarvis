"""Read Capability over the Focus page (#557).

``focus.week`` answers "how was my focus this week?" (also "last week", "this
month") from the same read the Focus page draws: ``mental.focus_week``. It adds
coaching's change and "Next to try" pattern for the current week. It returns
prose, writes nothing and emits no View Component.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.coaching import focus as coaching_focus
from app.domains.mental.focus_week import get_focus_week, period_bounds
from app.domains.mental.schemas import FocusWeekResponse


class FocusWeekInput(BaseModel):
    period: Literal["week", "month"] = Field(default="week")
    when: Literal["this", "last"] = Field(default="this")


class FocusWeekRead(BaseModel):
    start: str
    end: str
    text: str


def _span(minutes: float | None) -> str:
    total = int(round(minutes or 0))
    hours, rest = divmod(total, 60)
    if hours and rest:
        return f"{hours}h {rest}m"
    return f"{hours}h" if hours else f"{rest}m"


def _change_clause(change: float | None, *, unit: str = "") -> str:
    if change is None or round(change) == 0:
        return ""
    sign = "+" if change > 0 else "-"
    return f" ({sign}{_span(abs(change)) if unit == 'time' else int(abs(round(change)))} vs before)"


def focus_week_text(week: FocusWeekResponse) -> str:
    """The week in prose: focused time, distraction in focus, why, and the change."""
    figures = week.figures
    label = "month" if week.period == "month" else "week"
    lines = [f"Focus, {label} of {week.start.isoformat()} to {week.end.isoformat()}:"]

    focused = figures.focused_minutes
    line = f"Focused {_span(focused.value)}"
    if figures.target_minutes is not None:
        line += (
            f"; the daily target is {_span(figures.target_minutes)}, reached on "
            f"{int(figures.target_days_hit.value or 0)} of {figures.target_days} days"
        )
    lines.append(line + _change_clause(focused.change, unit="time") + ".")

    opens = int(figures.in_focus_opens.value or 0)
    distraction = sum(day.in_focus_minutes for day in week.days)
    if opens or distraction:
        line = (
            f"Distraction during focus: {opens} tracked-app "
            f"open{'s' if opens != 1 else ''}, {_span(distraction)}"
        )
        if week.in_focus_apps:
            top = week.in_focus_apps[0]
            line += f"; top app {top.label} ({top.opens} opens, {_span(top.minutes)})"
        lines.append(line + _change_clause(figures.in_focus_opens.change) + ".")
    else:
        lines.append("No tracked-app use during focus blocks.")

    why = week.why
    if why.themes:
        top_theme = why.themes[0]
        lines.append(
            f'Top reason on pauses: "{top_theme.label}" ({top_theme.count} answers, '
            f'for example "{top_theme.example_quote}").'
        )
    elif why.answer_count:
        lines.append(
            f"{why.answer_count} pause answer{'s' if why.answer_count != 1 else ''} so far; "
            f"themes appear at {why.min_answers}."
        )
    if why.pauses.total:
        lines.append(
            f"Pauses: {why.pauses.total} ({why.pauses.answered} answered, "
            f"{why.pauses.back} went back, {why.pauses.skip} skipped)."
        )
    return "\n".join(lines)


def _bare(text: str | None) -> str:
    """The owner's or a pattern's sentence without its closing punctuation, to join into prose."""
    return (text or "").strip().rstrip(".!?;:, ").strip()


@typed_runner(FocusWeekInput)
async def _run_focus_week(context: CapabilityContext, params: FocusWeekInput) -> CapabilityResult:
    start = context.today
    if params.when == "last":
        first, _ = period_bounds(start, params.period)
        start = first - timedelta(days=1)
    week = await get_focus_week(context.db, context.user_id, start, params.period)
    lines = [focus_week_text(week)]
    if params.when == "this" and params.period == "week":
        change = await coaching_focus.focus_change(context.db, context.user_id, context.today)
        if change.statement:
            lines.append(
                f"This week's change: {_bare(change.change.behaviour)}. {_bare(change.statement)}."
            )
        elif change.change is not None:
            lines.append(f"This week's change: {_bare(change.change.behaviour)}.")
        nxt = await coaching_focus.focus_next(context.db, context.user_id, context.today)
        if nxt.pattern is not None:
            lines.append(
                f"Next to try: {_bare(nxt.pattern.proposed_change)} "
                f"({_bare(nxt.pattern.statement)})."
            )
    output = FocusWeekRead(
        start=week.start.isoformat(), end=week.end.isoformat(), text="\n".join(lines)
    )
    return CapabilityResult(output=output.model_dump())


focus_week_capability = Capability(
    name="focus.week",
    memory_domain="planning",
    # The answer is this read's prose ("2 of 3 blocks completed"), not a write.
    reports=True,
    description=(
        "Read how focus went this week, last week or a month: focused time against "
        "target, distraction during focus with the top app, the top pause theme and "
        "this week's change. Same read as the Focus page."
    ),
    input_schema=FocusWeekInput,
    output_schema=FocusWeekRead,
    permission_scope=PermissionScope.read,
    run=_run_focus_week,
)
