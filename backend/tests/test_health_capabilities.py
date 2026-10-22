"""Seam 2: the health logging Capabilities.

Each logging Capability's `run` is exercised against the real test database,
asserting the domain effect and the undo wiring. The read Capabilities that back
the health View Components are exercised from real rows. These are wiring tests;
the domain services already have their own suites.

The meal-logging tests stub `MealExtractor.extract` rather than the model seam:
they assert what happens to an already-parsed meal (enrichment, qualifier
dropping, low-quality routing), so replacing the extractor output keeps them
focused on that boundary. The model seam itself is injectable per test through
`CapabilityContext(llm_factory=...)` (ADR-0010).
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.fitness import (
    DeficitInput,
    DeleteFitnessLogInput,
    LogWeightInput,
    LogWorkoutInput,
    RestoreWeightInput,
    WeightTrendInput,
)
from app.ai.capabilities.mental import LogMentalSessionInput, MoodInput
from app.ai.capabilities.nutrition import (
    LogMealInput,
    NutritionLogInput,
    SkipMealInput,
    UpdateNutritionLogInput,
)
from app.ai.capabilities.sleep import LogSleepInput, SleepSummaryInput
from app.ai.food_lookup import LookupResult
from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.fitness.weight_models import WeightLog
from app.domains.foods.models import FoodItem, MealIngredient
from app.domains.mental.models import MentalFitnessLog
from app.domains.nutrition.models import NutritionLog
from app.domains.sleep.models import SleepLog

LOGGING_CAPABILITIES = (
    "fitness.log_workout",
    "fitness.log_weight",
    "nutrition.log_meal",
    "sleep.log",
    "mental.log_session",
)


def _registry():
    return build_default_registry()


def _context(db, user_id):
    return CapabilityContext(db=db, user_id=user_id, today=date.today())


async def _rows(db, model, user_id):
    result = await db.execute(select(model).where(model.user_id == user_id))
    return result.scalars().all()


def test_health_logging_capabilities_declare_write_scope():
    registry = _registry()

    for name in LOGGING_CAPABILITIES:
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.write, name


def test_health_view_ids_are_registered_backend_side():
    from app.ai.capabilities.views import VIEW_COMPONENTS

    ids = {spec.id for spec in VIEW_COMPONENTS}
    assert {
        "fitness.weight_trend",
        "fitness.deficit",
        "nutrition.log",
        "sleep.summary",
        "mental.mood",
    } <= ids


def test_health_view_components_allowlist_inline_logging():
    from app.ai.capabilities.views import get_view_component_spec

    assert (
        get_view_component_spec("fitness.weight_trend").actions["log_weight"].capability
        == "fitness.log_weight"
    )
    assert (
        get_view_component_spec("fitness.deficit").actions["log_workout"].capability
        == "fitness.log_workout"
    )
    assert (
        get_view_component_spec("nutrition.log").actions["log_meal"].capability
        == "nutrition.log_meal"
    )


def test_sleep_and_mental_views_allowlist_their_logging_capabilities():
    from app.ai.capabilities.views import get_view_component_spec

    sleep = get_view_component_spec("sleep.summary")
    assert sleep is not None
    assert sleep.actions["log"].capability == "sleep.log"

    mental = get_view_component_spec("mental.mood")
    assert mental is not None
    assert mental.actions["log"].capability == "mental.log_session"


@pytest.mark.asyncio
async def test_fitness_deficit_capability_returns_the_existing_chart_for_conversation(
    db, sample_user
):
    capability = _registry().get("fitness.deficit")

    result = await capability.run(_context(db, sample_user.id), DeficitInput())

    assert result.output["window"] == "7d"
    assert {"total_kcal", "from_diet", "from_workouts"} <= result.output["summary"].keys()
    assert [view.component_id for view in result.views] == ["fitness.deficit"]


@pytest.mark.asyncio
async def test_fitness_log_capability_persists_a_workout_and_offers_undo(db, sample_user):
    capability = _registry().get("fitness.log_workout")

    result = await capability.run(
        _context(db, sample_user.id),
        LogWorkoutInput(log_type="run", exercise_name="5k run", duration_minutes=30),
    )

    logs = await _rows(db, PhysicalFitnessLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].exercise_name == "5k run"
    assert logs[0].status == "confirmed"
    assert result.output["log_id"] == logs[0].id
    assert result.undo is not None
    assert result.undo.capability == "fitness.delete_log"
    assert result.undo.params == {"log_id": logs[0].id}


@pytest.mark.asyncio
async def test_fitness_delete_capability_removes_the_workout(db, sample_user):
    log = PhysicalFitnessLog(
        user_id=sample_user.id, date=date.today(), log_type="run", status="confirmed"
    )
    db.add(log)
    await db.flush()

    capability = _registry().get("fitness.delete_log")
    await capability.run(
        _context(db, sample_user.id),
        DeleteFitnessLogInput(log_id=log.id),
    )

    assert await _rows(db, PhysicalFitnessLog, sample_user.id) == []


@pytest.mark.asyncio
async def test_fitness_weight_trend_reads_real_weight_rows(db, sample_user):
    db.add(
        WeightLog(
            user_id=sample_user.id,
            date=date.today(),
            weight_kg=80.5,
            status="confirmed",
        )
    )
    await db.flush()

    capability = _registry().get("fitness.weight_trend")
    result = await capability.run(_context(db, sample_user.id), WeightTrendInput())

    assert len(result.views) == 1
    view = result.views[0]
    assert view.component_id == "fitness.weight_trend"
    assert [p["weight_kg"] for p in view.params["points"]] == [80.5]


@pytest.mark.asyncio
async def test_fitness_log_weight_persists_a_weigh_in_and_surfaces_the_trend(db, sample_user):
    capability = _registry().get("fitness.log_weight")

    result = await capability.run(
        _context(db, sample_user.id),
        LogWeightInput(weight_kg=92.4),
    )

    logs = await _rows(db, WeightLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].weight_kg == 92.4
    assert logs[0].date == date.today()
    assert logs[0].status == "confirmed"
    assert result.output["weight_kg"] == 92.4
    # The freshly logged weight shows up in the trend the view renders.
    assert [v.component_id for v in result.views] == ["fitness.weight_trend"]
    assert [p["weight_kg"] for p in result.views[0].params["points"]] == [92.4]


@pytest.mark.asyncio
async def test_fitness_log_weight_updates_the_same_day_entry(db, sample_user):
    capability = _registry().get("fitness.log_weight")

    await capability.run(_context(db, sample_user.id), LogWeightInput(weight_kg=92.4))
    await capability.run(_context(db, sample_user.id), LogWeightInput(weight_kg=92.1))

    logs = await _rows(db, WeightLog, sample_user.id)
    assert [log.weight_kg for log in logs] == [92.1]


@pytest.mark.asyncio
async def test_fitness_log_weight_records_an_undo_marker(db, sample_user):
    capability = _registry().get("fitness.log_weight")

    result = await capability.run(_context(db, sample_user.id), LogWeightInput(weight_kg=92.4))

    log = (await _rows(db, WeightLog, sample_user.id))[0]
    assert result.undo is not None
    assert result.undo.capability == "fitness.restore_weight"
    assert result.undo.params == {"log_id": log.id, "existed_before": False}


@pytest.mark.asyncio
async def test_restore_weight_removes_a_newly_created_weigh_in(db, sample_user):
    capability = _registry().get("fitness.log_weight")
    result = await capability.run(_context(db, sample_user.id), LogWeightInput(weight_kg=92.4))

    capability = _registry().get("fitness.restore_weight")
    await capability.run(
        _context(db, sample_user.id),
        RestoreWeightInput.model_validate(result.undo.params),
    )

    assert await _rows(db, WeightLog, sample_user.id) == []


@pytest.mark.asyncio
async def test_restore_weight_reverts_to_the_previous_weigh_in(db, sample_user):
    db.add(
        WeightLog(
            user_id=sample_user.id,
            date=date.today(),
            weight_kg=93.0,
            notes="morning",
            status="confirmed",
        )
    )
    await db.flush()

    capability = _registry().get("fitness.log_weight")
    result = await capability.run(
        _context(db, sample_user.id), LogWeightInput(weight_kg=92.4, notes="after gym")
    )

    assert result.undo is not None
    assert result.undo.params["existed_before"] is True
    assert result.undo.params["weight_kg"] == 93.0

    capability = _registry().get("fitness.restore_weight")
    await capability.run(
        _context(db, sample_user.id),
        RestoreWeightInput.model_validate(result.undo.params),
    )

    rows = await _rows(db, WeightLog, sample_user.id)
    assert len(rows) == 1
    assert rows[0].weight_kg == 93.0
    assert rows[0].notes == "morning"


def test_restore_weight_capability_is_registered_but_hidden_from_the_model():
    registry = _registry()

    capability = registry.get("fitness.restore_weight")
    assert capability is not None
    assert capability.permission_scope is PermissionScope.write
    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "fitness__restore_weight" not in tool_names


@pytest.mark.asyncio
async def test_fitness_log_weight_rejects_an_implausible_value(db, sample_user):
    capability = _registry().get("fitness.log_weight")

    with pytest.raises(ValueError):
        await capability.run(_context(db, sample_user.id), LogWeightInput(weight_kg=5))

    assert await _rows(db, WeightLog, sample_user.id) == []


@pytest.mark.asyncio
async def test_nutrition_log_capability_persists_a_meal_and_surfaces_the_log(db, sample_user):
    capability = _registry().get("nutrition.log_meal")

    result = await capability.run(
        _context(db, sample_user.id),
        LogMealInput(description="Chicken salad", meal_type="lunch", total_kcal=450),
    )

    logs = await _rows(db, NutritionLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].description == "Chicken salad"
    assert logs[0].status == "confirmed"
    assert result.output["log_id"] == logs[0].id
    assert result.undo is not None
    assert result.undo.capability == "nutrition.delete_log"
    assert result.undo.params == {"log_id": logs[0].id}
    assert [v.component_id for v in result.views] == ["nutrition.log"]
    assert result.views[0].params["meals"][0]["description"] == "Chicken salad"


@pytest.mark.asyncio
async def test_nutrition_log_capability_calculates_nutrients_from_description(
    db, sample_user, monkeypatch
):
    db.add(
        FoodItem(
            name="toned milk",
            name_normalized="toned milk",
            aliases=[],
            kcal_per_100g=60,
            protein_g_per_100g=3.1,
            carbs_g_per_100g=4.8,
            fat_g_per_100g=3,
            source="seed",
            confidence="high",
        )
    )
    await db.flush()

    async def extract_meal(*_args, **_kwargs):
        return FullExtractionResult(
            items=[
                ExtractedItem(
                    type="meal",
                    body_text="200ml toned milk",
                    parsed_data={
                        "meal_type": "breakfast",
                        "description": "200ml toned milk",
                        "ingredients": [
                            {
                                "raw_text": "200ml toned milk",
                                "name": "toned milk",
                                "qty": 200,
                                "unit": "ml",
                            }
                        ],
                    },
                    confidence=0.95,
                )
            ]
        )

    monkeypatch.setattr("app.ai.extractors.meal.MealExtractor.extract", extract_meal)

    capability = _registry().get("nutrition.log_meal")
    result = await capability.run(
        _context(db, sample_user.id),
        LogMealInput(description="200ml toned milk", meal_type="breakfast"),
    )

    logs = await _rows(db, NutritionLog, sample_user.id)
    ingredients = (await db.execute(select(MealIngredient))).scalars().all()
    assert logs[0].total_kcal == pytest.approx(120)
    assert [ingredient.name for ingredient in ingredients] == ["toned milk"]
    assert result.views[0].params["meals"][0]["total_kcal"] == pytest.approx(120)
    # The summary must carry the estimate we computed, or the model offers to
    # "add a calorie estimate" for a meal it already estimated.
    assert "(120 kcal)" in result.output["summary"]


@pytest.mark.asyncio
async def test_nutrition_log_meal_estimates_dish_and_drops_less_oil_modifier(
    db, sample_user, monkeypatch
):
    db.add(
        FoodItem(
            name="dalia upma",
            name_normalized="dalia upma",
            aliases=[],
            kcal_per_100g=120,
            protein_g_per_100g=3,
            carbs_g_per_100g=18,
            fat_g_per_100g=4,
            source="seed",
            confidence="high",
        )
    )
    await db.flush()

    async def extract_meal(*_args, **_kwargs):
        return FullExtractionResult(
            items=[
                ExtractedItem(
                    type="meal",
                    body_text="450g dalia upma made with less oil",
                    parsed_data={
                        "meal_type": "lunch",
                        "description": "450g dalia upma made with less oil",
                        "ingredients": [
                            {
                                "raw_text": "450g dalia upma",
                                "name": "dalia upma",
                                "qty": 450,
                                "unit": "g",
                            },
                            {
                                "raw_text": "less oil",
                                "name": "oil",
                                "qty": 1,
                                "unit": "tsp",
                            },
                        ],
                    },
                    confidence=0.9,
                )
            ]
        )

    monkeypatch.setattr("app.ai.extractors.meal.MealExtractor.extract", extract_meal)

    capability = _registry().get("nutrition.log_meal")
    result = await capability.run(
        _context(db, sample_user.id),
        LogMealInput(
            description="450g dalia upma made with less oil",
            meal_type="lunch",
        ),
    )

    logs = await _rows(db, NutritionLog, sample_user.id)
    ingredients = (await db.execute(select(MealIngredient))).scalars().all()
    assert logs[0].total_kcal == pytest.approx(540)
    # "less oil" is how the dish was made, not an additive ingredient.
    assert [ingredient.name for ingredient in ingredients] == ["dalia upma"]
    assert "(540 kcal)" in result.output["summary"]
    assert "doesn't adjust for 'less oil'" in result.output["summary"]
    assert logs[0].notes is not None and "less oil" in logs[0].notes


def test_preparation_qualifier_helpers():
    from app.ai.capabilities.nutrition import (
        _drop_qualifier_ingredients,
        _preparation_qualifiers,
    )

    assert _preparation_qualifiers("450g dalia upma made with less oil") == ["less oil"]
    assert _preparation_qualifiers("upma with extra ghee and no sugar") == [
        "extra ghee",
        "no sugar",
    ]
    assert _preparation_qualifiers("450g upma with 1 tbsp oil") == []
    ingredients = [
        {"name": "dalia upma"},
        {"name": "oil"},
        {"name": "low fat yogurt"},
    ]
    assert _drop_qualifier_ingredients(ingredients, ["less oil"]) == [
        {"name": "dalia upma"},
        {"name": "low fat yogurt"},
    ]


@pytest.mark.asyncio
async def test_nutrition_log_meal_asks_for_clarification_instead_of_writing(
    db, sample_user, monkeypatch
):
    async def extract_meal(*_args, **_kwargs):
        return FullExtractionResult(
            items=[
                ExtractedItem(
                    type="meal",
                    body_text="1 gobblygook of zorblax",
                    parsed_data={
                        "meal_type": "lunch",
                        "description": "1 gobblygook of zorblax",
                        "ingredients": [
                            {
                                "raw_text": "1 gobblygook of zorblax",
                                "name": "zorblax",
                                "qty": 1,
                                "unit": "gobblygook",
                            }
                        ],
                    },
                    confidence=0.4,
                )
            ]
        )

    async def unresolved_lookup(_self, name):
        return LookupResult(
            food_item=None,
            source="unresolved",
            confidence="low",
            issue=f"{name}: lookup failed",
        )

    monkeypatch.setattr("app.ai.extractors.meal.MealExtractor.extract", extract_meal)
    monkeypatch.setattr("app.ai.food_lookup.FoodLookup.resolve", unresolved_lookup)

    capability = _registry().get("nutrition.log_meal")
    result = await capability.run(
        _context(db, sample_user.id),
        LogMealInput(description="1 gobblygook of zorblax", meal_type="lunch"),
    )

    assert await _rows(db, NutritionLog, sample_user.id) == []
    assert result.undo is None
    assert result.views == []
    assert result.output["needs_clarification"] is True
    assert result.output["question"]


@pytest.mark.asyncio
async def test_nutrition_update_log_edits_a_meal_and_is_undoable(db, sample_user):
    log = NutritionLog(
        user_id=sample_user.id,
        date=date.today(),
        meal_type="lunch",
        description="Chicken salad",
        status="confirmed",
    )
    db.add(log)
    await db.flush()

    capability = _registry().get("nutrition.update_log")
    result = await capability.run(
        _context(db, sample_user.id),
        UpdateNutritionLogInput(log_id=log.id, description="Chicken salad bowl", total_kcal=520),
    )

    await db.refresh(log)
    assert log.description == "Chicken salad bowl"
    assert log.total_kcal == 520
    assert result.undo is not None
    assert result.undo.capability == "nutrition.update_log"
    assert result.undo.params["log_id"] == log.id
    assert result.undo.params["description"] == "Chicken salad"
    assert [v.component_id for v in result.views] == ["nutrition.log"]


@pytest.mark.asyncio
async def test_nutrition_update_log_can_move_a_meal_to_another_type(db, sample_user):
    log = NutritionLog(
        user_id=sample_user.id,
        date=date.today(),
        meal_type="lunch",
        description="Chicken salad",
        status="confirmed",
    )
    db.add(log)
    await db.flush()

    capability = _registry().get("nutrition.update_log")
    result = await capability.run(
        _context(db, sample_user.id),
        UpdateNutritionLogInput(log_id=log.id, meal_type="dinner"),
    )

    await db.refresh(log)
    assert log.meal_type == "dinner"
    assert [v.component_id for v in result.views] == ["nutrition.log"]
    assert result.undo is not None
    assert result.undo.params["meal_type"] == "lunch"


@pytest.mark.asyncio
async def test_nutrition_skip_meal_creates_a_skipped_log_and_is_undoable(db, sample_user):
    capability = _registry().get("nutrition.skip_meal")
    result = await capability.run(
        _context(db, sample_user.id),
        SkipMealInput(date=date.today(), meal_type="breakfast"),
    )

    logs = await _rows(db, NutritionLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].is_skipped is True
    assert result.undo is not None
    assert result.undo.capability == "nutrition.delete_log"
    assert result.undo.params == {"log_id": logs[0].id}
    assert [v.component_id for v in result.views] == ["nutrition.log"]


@pytest.mark.asyncio
async def test_nutrition_log_view_reads_real_meals_for_a_date(db, sample_user):
    day = date.today() - timedelta(days=1)
    db.add(
        NutritionLog(
            user_id=sample_user.id,
            date=day,
            meal_type="dinner",
            description="Pasta",
            status="confirmed",
        )
    )
    await db.flush()

    capability = _registry().get("nutrition.log")
    result = await capability.run(_context(db, sample_user.id), NutritionLogInput(date=day))

    assert result.views[0].component_id == "nutrition.log"
    assert [m["description"] for m in result.views[0].params["meals"]] == ["Pasta"]


@pytest.mark.asyncio
async def test_sleep_log_capability_persists_sleep_and_surfaces_the_summary(db, sample_user):
    capability = _registry().get("sleep.log")

    result = await capability.run(
        _context(db, sample_user.id),
        LogSleepInput(quality_score=4, bed_time="23:00", wake_time="07:00"),
    )

    logs = await _rows(db, SleepLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].quality_score == 4
    assert logs[0].status == "confirmed"
    assert result.undo is not None
    assert result.undo.capability == "sleep.delete_log"
    assert result.undo.params == {"log_id": logs[0].id}
    assert [v.component_id for v in result.views] == ["sleep.summary"]
    assert result.views[0].params["logs"][0]["quality_score"] == 4


@pytest.mark.asyncio
async def test_sleep_summary_reads_real_sleep_rows(db, sample_user):
    db.add(
        SleepLog(
            user_id=sample_user.id,
            date=date.today(),
            nap_minutes=20,
            status="confirmed",
        )
    )
    await db.flush()

    capability = _registry().get("sleep.summary")
    result = await capability.run(_context(db, sample_user.id), SleepSummaryInput())

    assert result.views[0].component_id == "sleep.summary"
    assert [log["nap_minutes"] for log in result.views[0].params["logs"]] == [20]


@pytest.mark.asyncio
async def test_mental_log_capability_persists_a_session_and_surfaces_mood(db, sample_user):
    capability = _registry().get("mental.log_session")

    result = await capability.run(
        _context(db, sample_user.id),
        LogMentalSessionInput(session_type="meditation", mood_score=7, duration_minutes=15),
    )

    logs = await _rows(db, MentalFitnessLog, sample_user.id)
    assert len(logs) == 1
    assert logs[0].mood_score == 7
    assert logs[0].status == "confirmed"
    assert result.undo is not None
    assert result.undo.capability == "mental.delete_log"
    assert result.undo.params == {"log_id": logs[0].id}
    assert [v.component_id for v in result.views] == ["mental.mood"]
    assert result.views[0].params["logs"][0]["mood_score"] == 7


@pytest.mark.asyncio
async def test_mental_mood_reads_real_mental_rows(db, sample_user):
    db.add(
        MentalFitnessLog(
            user_id=sample_user.id,
            date=date.today(),
            session_type="journaling",
            mood_score=6,
            status="confirmed",
        )
    )
    await db.flush()

    capability = _registry().get("mental.mood")
    result = await capability.run(_context(db, sample_user.id), MoodInput())

    assert result.views[0].component_id == "mental.mood"
    assert [log["mood_score"] for log in result.views[0].params["logs"]] == [6]
