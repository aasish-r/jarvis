"""Capabilities over the mental fitness domain.

Thin wrappers over `app.domains.mental.service`; no domain logic lives here.
Logging a mental fitness session is a reversible write whose undo deletes the
row. The mood read surface is deliberately not exposed to the Assistant in v0:
the web never built a renderer for it and mood has no product consumer yet, so
emitting it produced a dead-end "This view isn't available yet" pane.
"""

from datetime import date as Date

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.domains.mental.service import (
    create_mental_log,
    delete_mental_log,
    get_mental_log,
)


class LogMentalSessionInput(BaseModel):
    session_type: str = Field(
        description="meditation, journaling, therapy, mood check-in, or similar."
    )
    date: Date | None = Field(default=None, description="Date; defaults to today.")
    duration_minutes: int | None = Field(default=None, ge=1)
    mood_score: int | None = Field(default=None, ge=1, le=10, description="Mood 1-10.")
    energy_level: int | None = Field(default=None, ge=1, le=10, description="Energy 1-10.")
    distraction_count: int | None = Field(default=None, ge=0)
    flow_state: bool | None = Field(default=None)
    emotional_notes: str | None = Field(default=None)


class LogMentalSessionOutput(BaseModel):
    log_id: str
    summary: str


@typed_runner(LogMentalSessionInput)
async def _run_log_mental_session(
    context: CapabilityContext, params: LogMentalSessionInput
) -> CapabilityResult:
    day = params.date or context.today
    data = params.model_dump(exclude_none=True)
    data["date"] = day
    data["status"] = "confirmed"
    log = await create_mental_log(context.db, context.user_id, data)

    summary = f"Logged {params.session_type} for {day.isoformat()}"
    if params.mood_score is not None:
        summary += f" (mood {params.mood_score}/10)"
    output = LogMentalSessionOutput(log_id=log.id, summary=summary)

    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="mental.delete_log", params={"log_id": log.id}),
    )


log_mental_session_capability = Capability(
    name="mental.log_session",
    day_param="date",
    description=(
        "Log mental fitness: mood, meditation, journaling, therapy, energy, or "
        "mindfulness. Use when the user shares how they feel or a wellbeing "
        "activity. Applies immediately; undoable."
    ),
    input_schema=LogMentalSessionInput,
    output_schema=LogMentalSessionOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_mental_session,
)


class DeleteMentalLogInput(BaseModel):
    log_id: str = Field(description="Id of the mental fitness log to delete.")


class DeleteMentalLogOutput(BaseModel):
    deleted: bool
    log_id: str


@typed_runner(DeleteMentalLogInput)
async def _run_delete_mental_log(
    context: CapabilityContext, params: DeleteMentalLogInput
) -> CapabilityResult:
    log = await get_mental_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Mental fitness log '{params.log_id}' was not found.")
    await delete_mental_log(context.db, log)
    output = DeleteMentalLogOutput(deleted=True, log_id=params.log_id)
    return CapabilityResult(output=output.model_dump())


delete_mental_log_capability = Capability(
    name="mental.delete_log",
    description=(
        "Delete a mental fitness log. Destructive: requires confirmation; cannot "
        "be undone. It is the undo of a mental log."
    ),
    input_schema=DeleteMentalLogInput,
    output_schema=DeleteMentalLogOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_mental_log,
)
