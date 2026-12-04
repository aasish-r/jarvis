"""Capabilities over the three persisted reflection stores (T2/#301).

The product generates a daily, weekly and monthly reflection; until #301 the
Assistant could not read any of them, so "summarise last week" failed even though
the row exists. These are pure reads over ``app.domains.daily_reflections``,
``app.domains.weekly_summaries`` and ``app.domains.monthly_reflections``: each
returns the stored prose (narrative, patterns/wins, reflection question) plus a
``text`` field the Assistant can answer in words from. A missing period returns
an honest "nothing generated for that period" — a read never generates.

Dates resolve through ``CapabilityContext.today`` (the user-local clock), never
the server clock. With no explicit period the read uses the current period and,
when that has not been generated yet, falls back to the latest stored row; an
explicit period is answered exactly (empty when nothing was generated).
"""

from datetime import date as DateType
from datetime import timedelta

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.core.time import week_span
from app.domains.daily_reflections import service as daily_service
from app.domains.monthly_reflections import service as monthly_service
from app.domains.weekly_summaries import service as weekly_service

_WEEK_DAYS = 7


def _month_start(day: DateType) -> DateType:
    return DateType(day.year, day.month, 1)


# --- daily ------------------------------------------------------------------


class ReflectionsDailyInput(BaseModel):
    date: DateType | None = Field(
        default=None,
        description="Local date (YYYY-MM-DD); defaults to today, then the latest.",
    )


class DailyReflectionRead(BaseModel):
    date: DateType
    generated: bool
    narrative: str | None = None
    reflection_question: str | None = None
    push_level: int | None = None
    text: str


@typed_runner(ReflectionsDailyInput)
async def _run_daily(context: CapabilityContext, params: ReflectionsDailyInput) -> CapabilityResult:
    day = params.date or context.today
    reflection = await daily_service.get_by_day(context.db, context.user_id, day)
    if reflection is None and params.date is None:
        # The current day's summary arrives at 22:00 local; until then the most
        # recent stored one is the honest "latest" answer.
        reflection = await daily_service.get_latest(context.db, context.user_id)
    if reflection is None:
        output = DailyReflectionRead(
            date=day,
            generated=False,
            text=f"Nothing generated for {day.isoformat()} yet.",
        )
    else:
        text = (
            f"Daily reflection for {reflection.date.isoformat()}:\n\n"
            f"{reflection.narrative}\n\n"
            f"Reflection question: {reflection.reflection_question}"
        )
        output = DailyReflectionRead(
            date=reflection.date,
            generated=True,
            narrative=reflection.narrative,
            reflection_question=reflection.reflection_question,
            push_level=reflection.push_level_used,
            text=text,
        )
    return CapabilityResult(output=output.model_dump(mode="json"))


reflections_daily_capability = Capability(
    name="reflections.daily",
    # The answer is this read's prose, not a write: its figures are not claims.
    reports=True,
    description=(
        "Read the stored daily reflection (narrative + reflection question) for a "
        "local date; defaults to today then the latest. Read-only; never generates."
    ),
    input_schema=ReflectionsDailyInput,
    output_schema=DailyReflectionRead,
    permission_scope=PermissionScope.read,
    run=_run_daily,
)


# --- weekly -----------------------------------------------------------------


class ReflectionsWeeklyInput(BaseModel):
    week_start: DateType | None = Field(
        default=None,
        description=(
            "Any local date in the week; anchored to its Monday. Defaults to the "
            "current week, then the latest."
        ),
    )


class WeeklyReflectionRead(BaseModel):
    week_start: DateType
    week_end: DateType
    generated: bool
    narrative: str | None = None
    patterns: list[str] = Field(default_factory=list)
    wins: list[str] = Field(default_factory=list)
    reflection_question: str | None = None
    text: str


def _weekly_text(summary: WeeklyReflectionRead) -> str:
    lines = [
        f"Weekly reflection for the week of {summary.week_start.isoformat()} "
        f"to {summary.week_end.isoformat()}:",
        "",
        summary.narrative or "",
    ]
    if summary.wins:
        lines += ["", "Wins: " + "; ".join(summary.wins)]
    if summary.patterns:
        lines += ["", "Patterns: " + "; ".join(summary.patterns)]
    if summary.reflection_question:
        lines += ["", f"Reflection question: {summary.reflection_question}"]
    return "\n".join(lines).strip()


@typed_runner(ReflectionsWeeklyInput)
async def _run_weekly(
    context: CapabilityContext, params: ReflectionsWeeklyInput
) -> CapabilityResult:
    anchor = params.week_start or context.today
    week_start = week_span(anchor)[0]
    summary = await weekly_service.get_by_week(context.db, context.user_id, week_start)
    if summary is None and params.week_start is None:
        summary = await weekly_service.get_latest(context.db, context.user_id)
    resolved_start = summary.week_start if summary is not None else week_start
    resolved_end = resolved_start + timedelta(days=_WEEK_DAYS - 1)
    if summary is None:
        output = WeeklyReflectionRead(
            week_start=resolved_start,
            week_end=resolved_end,
            generated=False,
            text=(
                f"Nothing generated for the week of {resolved_start.isoformat()} "
                f"to {resolved_end.isoformat()}."
            ),
        )
    else:
        output = WeeklyReflectionRead(
            week_start=resolved_start,
            week_end=resolved_end,
            generated=True,
            narrative=summary.narrative,
            patterns=list(summary.patterns or []),
            wins=list(summary.wins or []),
            reflection_question=summary.reflection_question,
            text="",
        )
        output.text = _weekly_text(output)
    return CapabilityResult(output=output.model_dump(mode="json"))


reflections_weekly_capability = Capability(
    name="reflections.weekly",
    # The answer is this read's prose, not a write: its figures are not claims.
    reports=True,
    description=(
        "Read the stored weekly summary (narrative, patterns, wins, question) for "
        "the Monday-anchored week containing a date; defaults to the current week, "
        "then the latest. Read-only; never generates."
    ),
    input_schema=ReflectionsWeeklyInput,
    output_schema=WeeklyReflectionRead,
    permission_scope=PermissionScope.read,
    run=_run_weekly,
)


# --- monthly ----------------------------------------------------------------


class ReflectionsMonthlyInput(BaseModel):
    month_start: DateType | None = Field(
        default=None,
        description=(
            "Any local date in the month; anchored to its first day. Defaults to "
            "the current month, then the latest."
        ),
    )


class MonthlyReflectionRead(BaseModel):
    month_start: DateType
    generated: bool
    narrative: str | None = None
    reflection_question: str | None = None
    push_level: int | None = None
    text: str


@typed_runner(ReflectionsMonthlyInput)
async def _run_monthly(
    context: CapabilityContext, params: ReflectionsMonthlyInput
) -> CapabilityResult:
    anchor = params.month_start or context.today
    requested = _month_start(anchor)
    reflection = await monthly_service.get_by_month(context.db, context.user_id, requested)
    if reflection is None and params.month_start is None:
        reflection = await monthly_service.get_latest(context.db, context.user_id)
    month_start = reflection.month_start if reflection is not None else requested
    if reflection is None:
        output = MonthlyReflectionRead(
            month_start=month_start,
            generated=False,
            text=f"Nothing generated for the month of {month_start.isoformat()}.",
        )
    else:
        text = (
            f"Monthly reflection for {reflection.month_start.isoformat()}:\n\n"
            f"{reflection.narrative}\n\n"
            f"Reflection question: {reflection.reflection_question}"
        )
        output = MonthlyReflectionRead(
            month_start=reflection.month_start,
            generated=True,
            narrative=reflection.narrative,
            reflection_question=reflection.reflection_question,
            push_level=reflection.push_level_used,
            text=text,
        )
    return CapabilityResult(output=output.model_dump(mode="json"))


reflections_monthly_capability = Capability(
    name="reflections.monthly",
    # The answer is this read's prose, not a write: its figures are not claims.
    reports=True,
    description=(
        "Read the stored monthly reflection (narrative + reflection question) for a "
        "local month; defaults to the current month, then the latest. Read-only; "
        "never generates."
    ),
    input_schema=ReflectionsMonthlyInput,
    output_schema=MonthlyReflectionRead,
    permission_scope=PermissionScope.read,
    run=_run_monthly,
)
