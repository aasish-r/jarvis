"""Capabilities over the fitness domain.

Thin wrappers over `app.domains.fitness`; no domain logic lives here. Logging a
workout is a reversible write whose undo deletes the row. The weight trend is
read from real `WeightLog` rows so the View Component renders real data.
"""

from datetime import date as Date

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    ViewReference,
    typed_runner,
)
from app.domains.fitness.charts import deficit_chart, weight_chart
from app.domains.fitness.service import (
    create_fitness_log,
    delete_fitness_log,
    get_fitness_log,
)
from app.domains.fitness.weight_service import (
    delete_weight_log,
    get_confirmed_weight_for_date,
    get_weight_log,
    upsert_weight,
    validate_weight,
)

WEIGHT_TREND_COMPONENT_ID = "fitness.weight_trend"
DEFICIT_COMPONENT_ID = "fitness.deficit"


class LogWorkoutInput(BaseModel):
    log_type: str = Field(
        description="Kind of activity, e.g. 'run', 'strength training', 'walk', 'cycling'."
    )
    exercise_name: str | None = Field(
        default=None, description="Specific exercise if the user named one, e.g. '5k run'."
    )
    duration_minutes: int | None = Field(default=None, ge=1, description="Workout length.")
    value: float | None = Field(
        default=None, description="Optional quantity such as distance or steps."
    )
    unit: str | None = Field(default=None, description="Unit for value, e.g. 'km' or 'steps'.")
    date: Date | None = Field(default=None, description="Date of the workout; defaults to today.")
    notes: str | None = Field(default=None, description="Optional note.")


class LogWorkoutOutput(BaseModel):
    log_id: str
    summary: str


def _workout_summary(
    name: str, duration_minutes: int | None, value: float | None, unit: str | None, day: Date
) -> str:
    parts = [name]
    if value is not None and unit:
        parts.append(f"{value:g} {unit}")
    if duration_minutes:
        parts.append(f"for {duration_minutes} min")
    parts.append(f"on {day.isoformat()}")
    return "Logged " + " ".join(parts)


@typed_runner(LogWorkoutInput)
async def _run_log_workout(context: CapabilityContext, params: LogWorkoutInput) -> CapabilityResult:
    day = params.date or Date.today()
    data = params.model_dump(exclude_none=True)
    data["date"] = day
    data["status"] = "confirmed"
    log = await create_fitness_log(context.db, context.user_id, data)
    name = params.exercise_name or params.log_type
    summary = _workout_summary(name, params.duration_minutes, params.value, params.unit, day)
    output = LogWorkoutOutput(log_id=log.id, summary=summary)
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="fitness.delete_log", params={"log_id": log.id}),
    )


log_workout_capability = Capability(
    name="fitness.log_workout",
    description=(
        "Log a workout or physical activity for the user (a run, walk, gym session, "
        "cycling, steps). Use this whenever the user says they exercised, trained, or "
        "moved. The write applies immediately and can be undone."
    ),
    input_schema=LogWorkoutInput,
    output_schema=LogWorkoutOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_workout,
)


class WeightTrendInput(BaseModel):
    window: str = Field(
        default="30d",
        pattern="^(30d|90d|1y)$",
        description="How far back to show the weight trend.",
    )


class WeightPoint(BaseModel):
    date: str
    weight_kg: float
    ma7: float | None = None


class WeightTrendOutput(BaseModel):
    window: str
    points: list[WeightPoint]


@typed_runner(WeightTrendInput)
async def _run_weight_trend(
    context: CapabilityContext, params: WeightTrendInput
) -> CapabilityResult:
    chart = await weight_chart(context.db, context.user_id, params.window, Date.today())
    output = WeightTrendOutput.model_validate(chart)
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=WEIGHT_TREND_COMPONENT_ID,
                title="Weight trend",
                params=payload,
            )
        ],
    )


weight_trend_capability = Capability(
    name="fitness.weight_trend",
    description=(
        "Show the user's weight trend over time as a chart. Use this when the user asks "
        "to see their weight, weight trend, or progress on the scale. This tool renders "
        "the chart itself, so do not also call view.show for it."
    ),
    input_schema=WeightTrendInput,
    output_schema=WeightTrendOutput,
    permission_scope=PermissionScope.read,
    run=_run_weight_trend,
)


class DeficitInput(BaseModel):
    window: str = Field(
        default="7d",
        pattern="^(7d|30d|90d)$",
        description="How far back to show the calorie-deficit summary.",
    )


class DeficitSummaryOutput(BaseModel):
    total_kcal: int
    fat_kg: float | None
    from_diet: int
    from_workouts: int


class DeficitOutput(BaseModel):
    window: str
    summary: DeficitSummaryOutput
    points: list[dict]


@typed_runner(DeficitInput)
async def _run_deficit(context: CapabilityContext, params: DeficitInput) -> CapabilityResult:
    payload = DeficitOutput.model_validate(
        await deficit_chart(context.db, context.user_id, params.window, Date.today())
    ).model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=DEFICIT_COMPONENT_ID,
                title="Calorie deficit",
                params=payload,
            )
        ],
    )


deficit_capability = Capability(
    name="fitness.deficit",
    description=(
        "Show the user's calorie deficit or surplus over time, including diet and activity "
        "contributions. Use this when the user asks how their calorie deficit is going."
    ),
    input_schema=DeficitInput,
    output_schema=DeficitOutput,
    permission_scope=PermissionScope.read,
    run=_run_deficit,
)


class LogWeightInput(BaseModel):
    weight_kg: float = Field(description="The user's body weight in kilograms.")
    date: Date | None = Field(default=None, description="Date of the weigh-in; defaults to today.")
    notes: str | None = Field(default=None, description="Optional note about the weigh-in.")


class LogWeightOutput(BaseModel):
    log_id: str
    weight_kg: float
    date: str
    summary: str


@typed_runner(LogWeightInput)
async def _run_log_weight(context: CapabilityContext, params: LogWeightInput) -> CapabilityResult:
    day = params.date or Date.today()
    error = validate_weight(params.weight_kg)
    if error:
        raise ValueError(error)
    # Snapshot the day's prior weigh-in before the upsert mutates it, so the
    # undo can restore the old value (or delete a freshly created row).
    prior = await get_confirmed_weight_for_date(context.db, context.user_id, day)
    prior_state = (
        {"weight_kg": prior.weight_kg, "notes": prior.notes} if prior is not None else None
    )
    log = await upsert_weight(
        context.db,
        context.user_id,
        params.weight_kg,
        day,
        notes=params.notes,
        replace_source=True,
    )
    summary = f"Logged {log.weight_kg:g} kg on {day.isoformat()}"
    output = LogWeightOutput(
        log_id=log.id,
        weight_kg=log.weight_kg,
        date=day.isoformat(),
        summary=summary,
    )
    if prior_state is None:
        undo_params: dict = {"log_id": log.id, "existed_before": False}
    else:
        undo_params = {
            "log_id": log.id,
            "existed_before": True,
            "weight_kg": prior_state["weight_kg"],
            "notes": prior_state["notes"],
        }
    # Surface the refreshed trend so the user sees the new point immediately.
    chart = await weight_chart(context.db, context.user_id, "30d", day)
    payload = WeightTrendOutput.model_validate(chart).model_dump(mode="json")
    return CapabilityResult(
        output=output.model_dump(mode="json"),
        views=[
            ViewReference(
                component_id=WEIGHT_TREND_COMPONENT_ID,
                title="Weight trend",
                params=payload,
            )
        ],
        undo=UndoSpec(capability="fitness.restore_weight", params=undo_params),
    )


log_weight_capability = Capability(
    name="fitness.log_weight",
    description=(
        "Log the user's body weight (a weigh-in) for a given day. Use this whenever the "
        "user says they weighed themselves or gives their weight for today. The write "
        "applies immediately and surfaces the updated weight trend."
    ),
    input_schema=LogWeightInput,
    output_schema=LogWeightOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_weight,
)


class DeleteFitnessLogInput(BaseModel):
    log_id: str = Field(description="Id of the workout log to delete.")


class DeleteFitnessLogOutput(BaseModel):
    deleted: bool
    log_id: str


@typed_runner(DeleteFitnessLogInput)
async def _run_delete_fitness_log(
    context: CapabilityContext, params: DeleteFitnessLogInput
) -> CapabilityResult:
    log = await get_fitness_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Workout log '{params.log_id}' was not found.")
    await delete_fitness_log(context.db, log)
    output = DeleteFitnessLogOutput(deleted=True, log_id=params.log_id)
    return CapabilityResult(output=output.model_dump())


delete_fitness_log_capability = Capability(
    name="fitness.delete_log",
    description=(
        "Permanently delete a workout log. This is destructive and cannot be undone, "
        "so it always requires the user's confirmation. Used to undo a log."
    ),
    input_schema=DeleteFitnessLogInput,
    output_schema=DeleteFitnessLogOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_fitness_log,
)


class RestoreWeightInput(BaseModel):
    """Internal inverse of ``fitness.log_weight``.

    Not offered to the model (``hidden``); only referenced by that write's
    ``UndoSpec``, so the Conversation's undo route can restore the day's prior
    weigh-in — or delete the row when no weigh-in existed before.
    """

    log_id: str = Field(description="Id of the weigh-in created or updated by the write.")
    existed_before: bool = Field(
        default=False,
        description="Whether a confirmed weigh-in already existed for the day.",
    )
    weight_kg: float | None = Field(default=None, description="The prior weight to restore.")
    notes: str | None = Field(default=None, description="The prior notes to restore.")


class RestoreWeightOutput(BaseModel):
    log_id: str
    restored: bool


@typed_runner(RestoreWeightInput)
async def _run_restore_weight(
    context: CapabilityContext, params: RestoreWeightInput
) -> CapabilityResult:
    log = await get_weight_log(context.db, context.user_id, params.log_id)
    if log is None:
        # Already gone (e.g. a second undo); nothing left to reverse.
        return CapabilityResult(
            output=RestoreWeightOutput(log_id=params.log_id, restored=False).model_dump()
        )
    if params.existed_before:
        if params.weight_kg is not None:
            log.weight_kg = params.weight_kg
        log.notes = params.notes
        await context.db.flush()
        await context.db.refresh(log)
    else:
        await delete_weight_log(context.db, log)
    return CapabilityResult(
        output=RestoreWeightOutput(log_id=params.log_id, restored=True).model_dump()
    )


restore_weight_capability = Capability(
    name="fitness.restore_weight",
    description=(
        "Internal: restore a weigh-in to its prior value, or remove it when it did "
        "not exist. Used only to undo fitness.log_weight and never called directly."
    ),
    input_schema=RestoreWeightInput,
    output_schema=RestoreWeightOutput,
    permission_scope=PermissionScope.write,
    run=_run_restore_weight,
    hidden=True,
)
