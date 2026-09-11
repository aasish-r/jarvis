"""Capabilities over the sleep domain.

Thin wrappers over `app.domains.sleep.service`; no domain logic lives here.
Logging sleep is a reversible write whose undo deletes the row. The sleep View
Component is built from real `SleepLog` rows.
"""

from datetime import date as Date
from datetime import time, timedelta

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
    ViewReference,
)
from app.domains.sleep.models import SleepLog
from app.domains.sleep.service import (
    create_sleep_log,
    delete_sleep_log,
    get_sleep_log,
    list_sleep_logs,
)

SLEEP_SUMMARY_COMPONENT_ID = "sleep.summary"


def _clock(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value is not None else None


class SleepEntry(BaseModel):
    id: str
    date: str
    bed_time: str | None = None
    wake_time: str | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None


class SleepSummaryView(BaseModel):
    logs: list[SleepEntry]


def _sleep_entry(log: SleepLog) -> SleepEntry:
    return SleepEntry(
        id=log.id,
        date=log.date.isoformat(),
        bed_time=_clock(log.bed_time),
        wake_time=_clock(log.wake_time),
        quality_score=log.quality_score,
        nap_minutes=log.nap_minutes,
        notes=log.notes,
    )


async def _recent_sleep(context: CapabilityContext, days: int) -> list[SleepLog]:
    logs = await list_sleep_logs(context.db, context.user_id)
    cutoff = Date.today() - timedelta(days=days - 1)
    recent = [log for log in logs if log.date >= cutoff]
    recent.sort(key=lambda log: log.date, reverse=True)
    return recent


async def _build_sleep_view(context: CapabilityContext, days: int) -> CapabilityResult:
    logs = await _recent_sleep(context, days)
    output = SleepSummaryView(logs=[_sleep_entry(log) for log in logs])
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=SLEEP_SUMMARY_COMPONENT_ID,
                title="Sleep",
                params=payload,
            )
        ],
    )


class LogSleepInput(BaseModel):
    date: Date | None = Field(default=None, description="Date of the sleep; defaults to today.")
    bed_time: time | None = Field(default=None, description="Time they went to bed.")
    wake_time: time | None = Field(default=None, description="Time they woke up.")
    quality_score: int | None = Field(default=None, ge=1, le=5, description="Quality 1-5.")
    nap_minutes: int | None = Field(default=None, ge=0, description="Nap length in minutes.")
    notes: str | None = Field(default=None)


class LogSleepOutput(BaseModel):
    log_id: str
    summary: str


async def _run_log_sleep(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, LogSleepInput)
    day = params.date or Date.today()
    data = params.model_dump(exclude_none=True)
    data["date"] = day
    data["status"] = "confirmed"
    log = await create_sleep_log(context.db, context.user_id, data)

    summary = f"Logged sleep for {day.isoformat()}"
    if params.quality_score is not None:
        summary += f" (quality {params.quality_score}/5)"
    output = LogSleepOutput(log_id=log.id, summary=summary)

    view_result = await _build_sleep_view(context, 7)
    return CapabilityResult(
        output=output.model_dump(),
        views=view_result.views,
        undo=UndoSpec(capability="sleep.delete_log", params={"log_id": log.id}),
    )


log_sleep_capability = Capability(
    name="sleep.log",
    description=(
        "Log the user's sleep for a night — bedtime, wake time, quality, or naps. Use this "
        "whenever the user says how they slept. The write applies immediately and can be "
        "undone, and the sleep view is shown."
    ),
    input_schema=LogSleepInput,
    output_schema=LogSleepOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_log_sleep,
)


class SleepSummaryInput(BaseModel):
    days: int = Field(default=7, ge=1, le=60, description="How many recent days to show.")


async def _run_sleep_summary(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, SleepSummaryInput)
    return await _build_sleep_view(context, params.days)


sleep_summary_capability = Capability(
    name="sleep.summary",
    description=(
        "Show the user's recent sleep as a summary. Use this when the user asks how they "
        "have been sleeping or to see their sleep."
    ),
    input_schema=SleepSummaryInput,
    output_schema=SleepSummaryView,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run_sleep_summary,
)


class DeleteSleepLogInput(BaseModel):
    log_id: str = Field(description="Id of the sleep log to delete.")


class DeleteSleepLogOutput(BaseModel):
    deleted: bool
    log_id: str


async def _run_delete_sleep_log(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, DeleteSleepLogInput)
    log = await get_sleep_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Sleep log '{params.log_id}' was not found.")
    await delete_sleep_log(context.db, log)
    output = DeleteSleepLogOutput(deleted=True, log_id=params.log_id)
    return CapabilityResult(output=output.model_dump())


delete_sleep_log_capability = Capability(
    name="sleep.delete_log",
    description=(
        "Permanently delete a sleep log. This is destructive and cannot be undone, so it "
        "always requires the user's confirmation. Used to undo a sleep log."
    ),
    input_schema=DeleteSleepLogInput,
    output_schema=DeleteSleepLogOutput,
    permission_scope=PermissionScope.destructive,
    model_tier=ModelTier.fast,
    run=_run_delete_sleep_log,
)
