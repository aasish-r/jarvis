"""Capabilities over the mental fitness domain.

Thin wrappers over `app.domains.mental.service`; no domain logic lives here.
Logging a mental fitness session is a reversible write whose undo deletes the
row. The mood View Component is built from real `MentalFitnessLog` rows.
"""

from datetime import date as Date
from datetime import timedelta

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
from app.domains.mental.models import MentalFitnessLog
from app.domains.mental.service import (
    create_mental_log,
    delete_mental_log,
    get_mental_log,
    list_mental_logs,
)

MOOD_COMPONENT_ID = "mental.mood"


class MoodEntry(BaseModel):
    id: str
    date: str
    session_type: str
    mood_score: int | None = None
    energy_level: int | None = None
    duration_minutes: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None


class MoodView(BaseModel):
    logs: list[MoodEntry]


def _mood_entry(log: MentalFitnessLog) -> MoodEntry:
    return MoodEntry(
        id=log.id,
        date=log.date.isoformat(),
        session_type=log.session_type,
        mood_score=log.mood_score,
        energy_level=log.energy_level,
        duration_minutes=log.duration_minutes,
        flow_state=log.flow_state,
        emotional_notes=log.emotional_notes,
    )


async def _recent_mental(context: CapabilityContext, days: int) -> list[MentalFitnessLog]:
    logs = await list_mental_logs(context.db, context.user_id)
    cutoff = Date.today() - timedelta(days=days - 1)
    recent = [
        log for log in logs if log.date >= cutoff and log.status in {"confirmed", "pending_review"}
    ]
    recent.sort(key=lambda log: log.date, reverse=True)
    return recent


async def _build_mood_view(context: CapabilityContext, days: int) -> CapabilityResult:
    logs = await _recent_mental(context, days)
    output = MoodView(logs=[_mood_entry(log) for log in logs])
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=MOOD_COMPONENT_ID,
                title="Mood",
                params=payload,
            )
        ],
    )


class LogMentalSessionInput(BaseModel):
    session_type: str = Field(
        description=(
            "Kind of mental fitness activity, e.g. 'meditation', 'journaling', "
            "'therapy', or 'mood check-in'."
        )
    )
    date: Date | None = Field(default=None, description="Date of the session; defaults to today.")
    duration_minutes: int | None = Field(default=None, ge=1)
    mood_score: int | None = Field(default=None, ge=1, le=10, description="Mood 1-10.")
    energy_level: int | None = Field(default=None, ge=1, le=10, description="Energy 1-10.")
    distraction_count: int | None = Field(default=None, ge=0)
    flow_state: bool | None = Field(default=None)
    emotional_notes: str | None = Field(default=None)


class LogMentalSessionOutput(BaseModel):
    log_id: str
    summary: str


async def _run_log_mental_session(
    context: CapabilityContext, params: BaseModel
) -> CapabilityResult:
    assert isinstance(params, LogMentalSessionInput)
    day = params.date or Date.today()
    data = params.model_dump(exclude_none=True)
    data["date"] = day
    data["status"] = "confirmed"
    log = await create_mental_log(context.db, context.user_id, data)

    summary = f"Logged {params.session_type} for {day.isoformat()}"
    if params.mood_score is not None:
        summary += f" (mood {params.mood_score}/10)"
    output = LogMentalSessionOutput(log_id=log.id, summary=summary)

    view_result = await _build_mood_view(context, 14)
    return CapabilityResult(
        output=output.model_dump(),
        views=view_result.views,
        undo=UndoSpec(capability="mental.delete_log", params={"log_id": log.id}),
    )


log_mental_session_capability = Capability(
    name="mental.log_session",
    description=(
        "Log the user's mental fitness — mood, meditation, journaling, therapy, energy, or a "
        "mindfulness session. Use this whenever the user shares how they feel or a mental "
        "wellbeing activity. The write applies immediately and can be undone."
    ),
    input_schema=LogMentalSessionInput,
    output_schema=LogMentalSessionOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_log_mental_session,
)


class MoodInput(BaseModel):
    days: int = Field(default=14, ge=1, le=90, description="How many recent days to show.")


async def _run_mood(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, MoodInput)
    return await _build_mood_view(context, params.days)


mood_capability = Capability(
    name="mental.mood",
    description=(
        "Show the user's recent mood and mental fitness. Use this when the user asks about "
        "their mood, how they have been feeling, or their mental fitness."
    ),
    input_schema=MoodInput,
    output_schema=MoodView,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run_mood,
)


class DeleteMentalLogInput(BaseModel):
    log_id: str = Field(description="Id of the mental fitness log to delete.")


class DeleteMentalLogOutput(BaseModel):
    deleted: bool
    log_id: str


async def _run_delete_mental_log(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, DeleteMentalLogInput)
    log = await get_mental_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Mental fitness log '{params.log_id}' was not found.")
    await delete_mental_log(context.db, log)
    output = DeleteMentalLogOutput(deleted=True, log_id=params.log_id)
    return CapabilityResult(output=output.model_dump())


delete_mental_log_capability = Capability(
    name="mental.delete_log",
    description=(
        "Permanently delete a mental fitness log. This is destructive and cannot be undone, "
        "so it always requires the user's confirmation. Used to undo a mental log."
    ),
    input_schema=DeleteMentalLogInput,
    output_schema=DeleteMentalLogOutput,
    permission_scope=PermissionScope.destructive,
    model_tier=ModelTier.fast,
    run=_run_delete_mental_log,
)
