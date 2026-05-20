"""Schema-level coverage for SPEC-1 (DB columns) and SPEC-2 (Pydantic) — Phase 4."""

from app.ai.schemas import ExtractedNutrition
from app.domains.nutrition.models import NutritionLog
from app.domains.nutrition.schemas import (
    MealPatchRequest,
    NutritionLogWithIngredients,
)


def test_extracted_nutrition_accepts_portion_fields():
    m = ExtractedNutrition(
        meal_type="lunch",
        prepared_total_g=506.0,
        consumed_g=250.0,
        consumed_fraction=0.5,
    )
    assert m.prepared_total_g == 506.0
    assert m.consumed_g == 250.0
    assert m.consumed_fraction == 0.5


def test_extracted_nutrition_defaults_portion_fields_to_none():
    m = ExtractedNutrition(meal_type="lunch")
    assert m.prepared_total_g is None
    assert m.consumed_g is None
    assert m.consumed_fraction is None


def test_extracted_nutrition_consumed_fraction_survives_pydantic_roundtrip():
    # Belt-and-braces: when the LLM emits consumed_fraction, Pydantic v2
    # default behavior would strip extras unless the field is declared.
    # This test catches regressions if someone removes the field.
    raw = {
        "meal_type": "lunch",
        "ingredients": [],
        "consumed_fraction": 0.33,
    }
    m = ExtractedNutrition.model_validate(raw)
    dumped = m.model_dump()
    assert dumped["consumed_fraction"] == 0.33


def test_meal_patch_request_carries_portion_fields():
    r = MealPatchRequest(prepared_total_g=506.0, consumed_g=250.0)
    assert r.prepared_total_g == 506.0
    assert r.consumed_g == 250.0
    # Absent: both None and excluded from `model_dump(exclude_unset=True)`.
    empty = MealPatchRequest()
    dumped = empty.model_dump(exclude_unset=True)
    assert "prepared_total_g" not in dumped
    assert "consumed_g" not in dumped


def test_nutrition_log_orm_exposes_portion_columns():
    # ORM-level smoke: the mapped columns exist with the expected types.
    cols = {c.name: c for c in NutritionLog.__table__.columns}
    assert "prepared_total_g" in cols
    assert "consumed_g" in cols
    assert cols["prepared_total_g"].nullable is True
    assert cols["consumed_g"].nullable is True


def test_nutrition_log_with_ingredients_response_serializes_portion_fields():
    # Build a minimal valid response payload and confirm both fields surface.
    from datetime import date

    payload = NutritionLogWithIngredients(
        id="abc",
        date=date(2026, 5, 20),
        meal_type="lunch",
        meal_name="salad",
        description="salad",
        consumed_at_time=None,
        total_kcal=363.0,
        total_protein_g=None,
        total_carbs_g=None,
        total_fat_g=None,
        total_fiber_g=None,
        is_cheat_meal=False,
        is_skipped=False,
        notes=None,
        status="confirmed",
        prepared_total_g=506.0,
        consumed_g=250.0,
    )
    dumped = payload.model_dump()
    assert dumped["prepared_total_g"] == 506.0
    assert dumped["consumed_g"] == 250.0
