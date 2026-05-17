import pytest

from app.ai.enrich import enrich_meal_extractions, is_low_quality_meal_extraction
from app.ai.schemas import ExtractedItem
from app.domains.foods.models import FoodItem


def test_is_low_quality_meal_missing_meal_type():
    assert is_low_quality_meal_extraction({"meal_type": None, "ingredients": []}) is True
    assert is_low_quality_meal_extraction({"meal_type": "", "ingredients": [{"x": 1}]}) is True


def test_is_low_quality_meal_empty_ingredients():
    assert is_low_quality_meal_extraction({"meal_type": "lunch", "ingredients": []}) is True


def test_is_low_quality_meal_zero_kcal_after_enrichment():
    pd = {
        "meal_type": "snack",
        "ingredients": [{"name": "xyz", "qty": 1, "unit": "piece"}],
        "total_kcal": 0,
    }
    assert is_low_quality_meal_extraction(pd) is True
    pd["total_kcal"] = None
    assert is_low_quality_meal_extraction(pd) is True


def test_is_low_quality_meal_full_passes_gate():
    pd = {
        "meal_type": "lunch",
        "ingredients": [{"name": "paneer", "qty": 200, "unit": "g"}],
        "total_kcal": 592.0,
    }
    assert is_low_quality_meal_extraction(pd) is False


def test_is_low_quality_meal_pre_enrichment_with_ingredients_passes():
    """Before enrichment, total_kcal is absent — that alone shouldn't trigger
    the gate (a fully-enriched downstream caller might still compute calories
    later)."""
    pd = {
        "meal_type": "lunch",
        "ingredients": [{"name": "paneer", "qty": 200, "unit": "g"}],
    }
    assert is_low_quality_meal_extraction(pd) is False


async def test_enrich_fills_macros_and_totals(db, sample_user):
    food = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=296,
        protein_g_per_100g=25,
        carbs_g_per_100g=3.5,
        fat_g_per_100g=21,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="200g paneer",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "paneer",
            "ingredients": [{"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"}],
            "is_cheat_meal": False,
        },
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    assert pd["total_kcal"] == pytest.approx(592, abs=1)
    ing = pd["ingredients"][0]
    assert ing["grams_equivalent"] == 200
    assert ing["source"] == "seed"


async def test_enrich_flags_unresolved(db, sample_user):
    item = ExtractedItem(
        type="meal",
        body_text="xyz",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "xyz",
            "ingredients": [
                {"raw_text": "1 xyz", "name": "xyz_unknown", "qty": 1, "unit": "piece"}
            ],
            "is_cheat_meal": False,
        },
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    assert pd["resolution_issues"]
    assert pd["ingredients"][0]["source"] == "unresolved"
