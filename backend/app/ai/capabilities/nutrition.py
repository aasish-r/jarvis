"""Capabilities over the nutrition domain.

Thin wrappers over `app.domains.nutrition.service`; no domain logic lives here.
Logging a meal is a reversible write whose undo deletes the row. The nutrition
log View Component is built from real `NutritionLog` rows.
"""

import re
from datetime import date as Date
from datetime import time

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
from app.ai.enrich import enrich_meal_extractions, is_low_quality_meal_extraction
from app.ai.extractors.meal import MealExtractor
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.service import (
    confirm_meal_with_ingredients,
    create_nutrition_log,
    create_skip,
    delete_nutrition_log,
    get_nutrition_log,
    list_nutrition_logs_for_day,
    update_nutrition_log,
)

NUTRITION_LOG_COMPONENT_ID = "nutrition.log"


class MealSummary(BaseModel):
    id: str
    date: str
    meal_type: str
    meal_name: str | None = None
    description: str
    total_kcal: float | None = None
    is_skipped: bool = False
    notes: str | None = None


class NutritionLogView(BaseModel):
    date: str
    meals: list[MealSummary]


def _meal_summary(log: NutritionLog) -> MealSummary:
    return MealSummary(
        id=log.id,
        date=log.date.isoformat(),
        meal_type=log.meal_type,
        meal_name=log.meal_name,
        description=log.description,
        total_kcal=log.total_kcal,
        is_skipped=log.is_skipped,
        notes=log.notes,
    )


def _sort_key(log: NutritionLog):
    return (log.consumed_at_time is None, log.consumed_at_time, log.meal_type)


async def _meals_for_day(context: CapabilityContext, day: Date) -> list[NutritionLog]:
    logs = await list_nutrition_logs_for_day(context.db, context.user_id, day)
    return sorted(logs, key=_sort_key)


async def _build_log_view(context: CapabilityContext, day: Date) -> CapabilityResult:
    meals = await _meals_for_day(context, day)
    output = NutritionLogView(date=day.isoformat(), meals=[_meal_summary(log) for log in meals])
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id=NUTRITION_LOG_COMPONENT_ID,
                title="Nutrition log",
                params=payload,
            )
        ],
    )


class LogMealInput(BaseModel):
    description: str = Field(
        min_length=1, description="What the user ate, e.g. 'chicken salad with rice'."
    )
    meal_type: str = Field(
        default="meal",
        description="One of 'breakfast', 'lunch', 'dinner', 'snack', or 'meal' if unsure.",
    )
    date: Date | None = Field(default=None, description="Date of the meal; defaults to today.")
    total_kcal: float | None = Field(default=None, ge=0, description="Calorie estimate if known.")
    total_protein_g: float | None = Field(default=None, ge=0)
    total_carbs_g: float | None = Field(default=None, ge=0)
    total_fat_g: float | None = Field(default=None, ge=0)
    water_ml: int | None = Field(default=None, ge=0)
    is_cheat_meal: bool = Field(default=False)
    notes: str | None = Field(default=None)


class LogMealOutput(BaseModel):
    log_id: str | None = None
    summary: str
    needs_clarification: bool = False
    question: str | None = None


# Preparation qualifiers ("less oil", "no sugar") describe HOW a dish was made,
# not an additive ingredient. A dish's standard calorie estimate does not model
# an unquantified modifier, so we (a) drop any modifier the extractor wrongly
# emitted as a separate ingredient and (b) state the assumption back to the user
# instead of inventing an oil quantity ("450g dalia upma made with less oil" must
# not become upma + 1 tsp oil).
_QUALIFIER_RE = re.compile(
    r"\b(?:less|no|low|without|light|reduced|extra|more)\s+"
    r"(?:oil|ghee|butter|sugar|salt|cream|cheese)\b",
    re.IGNORECASE,
)

# Qualifier targets safe to drop when they appear as standalone additive
# ingredients. Deliberately narrow: "low fat yogurt" is a dish, not a modifier.
_DROPPABLE_QUALIFIER_TARGETS = frozenset({"oil", "ghee", "butter", "sugar", "salt"})


def _preparation_qualifiers(description: str | None) -> list[str]:
    if not description:
        return []
    qualifiers: list[str] = []
    for match in _QUALIFIER_RE.finditer(description):
        text = match.group(0).lower()
        if text not in qualifiers:
            qualifiers.append(text)
    return qualifiers


def _drop_qualifier_ingredients(ingredients: list[dict], qualifiers: list[str]) -> list[dict]:
    targets = {
        qualifier.split()[-1]
        for qualifier in qualifiers
        if qualifier.split()[-1] in _DROPPABLE_QUALIFIER_TARGETS
    }
    if not targets:
        return ingredients
    return [ing for ing in ingredients if (ing.get("name") or "").strip().lower() not in targets]


def _qualifier_note(qualifiers: list[str]) -> str | None:
    if not qualifiers:
        return None
    joined = ", ".join(f"'{qualifier}'" for qualifier in qualifiers)
    return f"made with {joined}; calorie estimate uses standard values"


@typed_runner(LogMealInput)
async def _run_log_meal(context: CapabilityContext, params: LogMealInput) -> CapabilityResult:
    day = params.date or context.today
    qualifiers: list[str] = []
    if params.total_kcal is not None:
        data = params.model_dump(exclude_none=True)
        data["date"] = day
        data["status"] = "confirmed"
        log = await create_nutrition_log(context.db, context.user_id, data)
    else:
        qualifiers = _preparation_qualifiers(params.description)
        llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
        extracted = await MealExtractor(llm).extract(
            params.description, today=day, db=context.db, user_id=context.user_id
        )
        meal = next((item for item in extracted.items if item.type == "meal"), None)
        if meal is None:
            raise ValueError("Could not identify a meal to log.")
        if qualifiers:
            meal.parsed_data["ingredients"] = _drop_qualifier_ingredients(
                meal.parsed_data.get("ingredients") or [], qualifiers
            )
        enriched = (
            await enrich_meal_extractions(
                context.db,
                context.user_id,
                [meal],
                llm=llm,
                usda_api_key=getattr(settings, "usda_api_key", "") or "",
            )
        )[0]
        parsed = dict(enriched.parsed_data or {})
        parsed.update(
            description=params.description,
            meal_type=params.meal_type,
            water_ml=params.water_ml,
            is_cheat_meal=params.is_cheat_meal,
            notes=params.notes or parsed.get("notes") or _qualifier_note(qualifiers),
        )
        if is_low_quality_meal_extraction(parsed):
            output = LogMealOutput(
                summary=f"Not logged — need a portion or calories for: {params.description}",
                needs_clarification=True,
                question=(
                    f"I couldn't reliably estimate the calories for: {params.description}. "
                    "How much did you have (grams or a portion size), or roughly how many "
                    "calories was it?"
                ),
            )
            return CapabilityResult(output=output.model_dump())
        log = await confirm_meal_with_ingredients(
            context.db, context.user_id, parsed, source_id=None, log_date=day
        )

    # Use the persisted total, not just the tool-call argument: when the model
    # omits total_kcal and we estimate it ourselves, the summary must still carry
    # the number or the model asks the user "want me to add an estimate?" for a
    # meal it already estimated.
    kcal = log.total_kcal if log.total_kcal is not None else params.total_kcal
    parts = [f"Logged {params.meal_type}: {params.description}"]
    if kcal is not None:
        parts.append(f"({kcal:g} kcal)")
    if qualifiers:
        joined = ", ".join(f"'{qualifier}'" for qualifier in qualifiers)
        parts.append(f"Estimate uses standard values and doesn't adjust for {joined}.")
    output = LogMealOutput(log_id=log.id, summary=" ".join(parts))

    view_result = await _build_log_view(context, day)
    return CapabilityResult(
        output=output.model_dump(),
        views=view_result.views,
        undo=UndoSpec(capability="nutrition.delete_log", params={"log_id": log.id}),
    )


log_meal_capability = Capability(
    name="nutrition.log_meal",
    description=(
        "Log a breakfast, lunch, dinner, meal, snack, or drink the user ate. Use this whenever "
        "the user describes food they ate or want to record what they consumed. "
        "The write applies immediately and can be undone, and the nutrition log view is shown."
    ),
    input_schema=LogMealInput,
    output_schema=LogMealOutput,
    permission_scope=PermissionScope.write,
    run=_run_log_meal,
)


def _undo_value(value):
    return value.isoformat() if isinstance(value, Date | time) else value


class UpdateNutritionLogInput(BaseModel):
    log_id: str = Field(description="Id of the meal to update.")
    date: Date | None = None
    meal_type: str | None = None
    description: str | None = Field(default=None, min_length=1)
    meal_name: str | None = None
    consumed_at_time: time | None = None
    total_kcal: float | None = Field(default=None, ge=0)
    total_protein_g: float | None = Field(default=None, ge=0)
    total_carbs_g: float | None = Field(default=None, ge=0)
    total_fat_g: float | None = Field(default=None, ge=0)
    total_fiber_g: float | None = Field(default=None, ge=0)
    water_ml: int | None = Field(default=None, ge=0)
    is_cheat_meal: bool | None = None
    notes: str | None = None
    status: str | None = None


class UpdateNutritionLogOutput(BaseModel):
    log_id: str


@typed_runner(UpdateNutritionLogInput)
async def _run_update_log(
    context: CapabilityContext, params: UpdateNutritionLogInput
) -> CapabilityResult:
    log = await get_nutrition_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Meal '{params.log_id}' was not found.")
    changed = params.model_fields_set - {"log_id"}
    undo: dict = {"log_id": log.id}
    for field in changed:
        undo[field] = _undo_value(getattr(log, field))
    data = params.model_dump(exclude_unset=True, exclude={"log_id"})
    await update_nutrition_log(context.db, log, data)
    view_result = await _build_log_view(context, log.date)
    return CapabilityResult(
        output=UpdateNutritionLogOutput(log_id=log.id).model_dump(),
        views=view_result.views,
        undo=UndoSpec(capability="nutrition.update_log", params=undo),
    )


update_nutrition_log_capability = Capability(
    name="nutrition.update_log",
    description=(
        "Update a logged meal — its description, meal type, time, macros, notes, or "
        "status. Use this to correct or edit what the user ate. The write applies "
        "immediately and can be undone."
    ),
    input_schema=UpdateNutritionLogInput,
    output_schema=UpdateNutritionLogOutput,
    permission_scope=PermissionScope.write,
    run=_run_update_log,
)


class SkipMealInput(BaseModel):
    date: Date = Field(description="Date of the skipped meal.")
    meal_type: str = Field(
        description="Meal slot to skip: 'breakfast', 'lunch', 'dinner', or 'snack'."
    )


@typed_runner(SkipMealInput)
async def _run_skip_meal(context: CapabilityContext, params: SkipMealInput) -> CapabilityResult:
    log = await create_skip(context.db, context.user_id, params.date, params.meal_type)
    output = LogMealOutput(log_id=log.id, summary=f"Skipped {params.meal_type}")
    view_result = await _build_log_view(context, params.date)
    return CapabilityResult(
        output=output.model_dump(),
        views=view_result.views,
        undo=UndoSpec(capability="nutrition.delete_log", params={"log_id": log.id}),
    )


skip_meal_capability = Capability(
    name="nutrition.skip_meal",
    description=(
        "Mark a meal slot as skipped for a day, e.g. skipping breakfast. Use this when "
        "the user says they skipped a meal. The write applies immediately and can be undone."
    ),
    input_schema=SkipMealInput,
    output_schema=LogMealOutput,
    permission_scope=PermissionScope.write,
    run=_run_skip_meal,
)


class NutritionLogInput(BaseModel):
    date: Date | None = Field(default=None, description="Date to show; defaults to today.")


@typed_runner(NutritionLogInput)
async def _run_nutrition_log(
    context: CapabilityContext, params: NutritionLogInput
) -> CapabilityResult:
    return await _build_log_view(context, params.date or context.today)


nutrition_log_capability = Capability(
    name="nutrition.log",
    description=(
        "Show the user's nutrition log for a day as a list of meals. Use this when the "
        "user asks to see what they ate, their meals, or their nutrition."
    ),
    input_schema=NutritionLogInput,
    output_schema=NutritionLogView,
    permission_scope=PermissionScope.read,
    run=_run_nutrition_log,
)


class DeleteNutritionLogInput(BaseModel):
    log_id: str = Field(description="Id of the meal to delete.")


class DeleteNutritionLogOutput(BaseModel):
    deleted: bool
    log_id: str


@typed_runner(DeleteNutritionLogInput)
async def _run_delete_nutrition_log(
    context: CapabilityContext, params: DeleteNutritionLogInput
) -> CapabilityResult:
    log = await get_nutrition_log(context.db, context.user_id, params.log_id)
    if log is None:
        raise ValueError(f"Meal '{params.log_id}' was not found.")
    await delete_nutrition_log(context.db, log)
    output = DeleteNutritionLogOutput(deleted=True, log_id=params.log_id)
    return CapabilityResult(output=output.model_dump())


delete_nutrition_log_capability = Capability(
    name="nutrition.delete_log",
    description=(
        "Permanently delete a logged meal. This is destructive and cannot be undone, so "
        "it always requires the user's confirmation. Used to undo a meal log."
    ),
    input_schema=DeleteNutritionLogInput,
    output_schema=DeleteNutritionLogOutput,
    permission_scope=PermissionScope.destructive,
    run=_run_delete_nutrition_log,
)
