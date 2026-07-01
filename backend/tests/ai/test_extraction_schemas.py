from app.ai.schemas import (
    ExtractedTask,
    ExtractedFitnessMilestone,
    ExtractedNutrition,
    IngredientExtraction,
    ParsedTask,
    ProposedBlock,
)


def test_ingredient_extraction_minimal():
    ing = IngredientExtraction(
        raw_text="200g paneer", name="paneer", qty=200, unit="g", food_hint=None
    )
    assert ing.qty == 200


def test_extracted_nutrition_with_ingredients():
    meal = ExtractedNutrition(
        meal_type="lunch",
        meal_name="paneer bhurji",
        description="paneer bhurji with 200g paneer",
        consumed_at_time="13:30",
        ingredients=[
            IngredientExtraction(raw_text="200g paneer", name="paneer", qty=200, unit="g"),
        ],
        is_cheat_meal=False,
    )
    assert len(meal.ingredients) == 1
    assert meal.consumed_at_time == "13:30"


def test_extracted_fitness_milestone():
    m = ExtractedFitnessMilestone(title="Fit into old jeans", category="body_composition")
    assert m.category == "body_composition"


def test_extracted_nutrition_has_no_calories_field():
    # legacy `calories` field must be gone
    assert "calories" not in ExtractedNutrition.model_fields


def test_ingredient_extraction_supports_user_declared_kcal():
    from app.ai.schemas import IngredientExtraction

    ing = IngredientExtraction(
        raw_text="300 cal chips",
        name="chips",
        qty=1,
        unit="serving",
        kcal_user_declared=300,
    )
    assert ing.kcal_user_declared == 300


def test_ingredient_extraction_kcal_user_declared_optional():
    from app.ai.schemas import IngredientExtraction

    ing = IngredientExtraction(raw_text="200g paneer", name="paneer", qty=200, unit="g")
    assert ing.kcal_user_declared is None


def test_extracted_task_defaults_life_area_to_personal():
    task = ExtractedTask(title="Call amma")
    assert "life_area" in ExtractedTask.model_fields
    assert task.life_area == "personal"


def test_parsed_task_defaults_life_area_to_personal():
    task = ParsedTask(title="Call amma")
    assert "life_area" in ParsedTask.model_fields
    assert task.life_area == "personal"


def test_proposed_block_defaults_life_area_to_personal():
    block = ProposedBlock(
        starts_at="09:00",
        ends_at="10:00",
        block_type="task",
        reasoning="test",
    )
    assert "life_area" in ProposedBlock.model_fields
    assert block.life_area == "personal"
