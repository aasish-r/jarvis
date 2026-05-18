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


async def test_enrich_user_declared_kcal_with_food_match_back_scales_macros(db, sample_user):
    """When user declares kcal and food resolves, macros scale from per-100g ratio."""
    food = FoodItem(
        name="chips",
        name_normalized="chips",
        aliases=[],
        kcal_per_100g=540,
        protein_g_per_100g=7,
        carbs_g_per_100g=50,
        fat_g_per_100g=35,
        fiber_g_per_100g=4,
        source="seed",
        confidence="high",
    )
    db.add(food)
    await db.flush()

    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
    )

    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    # User-declared kcal is authoritative
    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    # Macros scaled from per-100g: ratio = 300/540 ≈ 0.5556
    # protein: 7 * 0.5556 ≈ 3.9; carbs: 50 * 0.5556 ≈ 27.8; fat: 35 * 0.5556 ≈ 19.4
    assert ing["protein_g"] == pytest.approx(3.9, abs=0.2)
    assert ing["carbs_g"] == pytest.approx(27.8, abs=0.5)
    assert ing["fat_g"] == pytest.approx(19.4, abs=0.5)
    assert ing["kcal_source"] == "user_declared"
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)


async def test_enrich_user_declared_kcal_with_no_food_match_uses_kcal_only(db, sample_user):
    """When user declares kcal and food does NOT resolve, kcal stands alone, macros are 0."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal mystery_food",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "mystery",
            "ingredients": [
                {
                    "raw_text": "300 cal mystery_food",
                    "name": "mystery_food_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                }
            ],
            "is_cheat_meal": False,
        },
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data
    ing = pd["ingredients"][0]

    assert ing["kcal"] == pytest.approx(300, abs=0.5)
    assert ing["protein_g"] == 0
    assert ing["carbs_g"] == 0
    assert ing["fat_g"] == 0
    assert ing["fiber_g"] is None
    assert ing["kcal_source"] == "user_declared"
    # total_kcal must include user-declared even when source is unresolved
    assert pd["total_kcal"] == pytest.approx(300, abs=0.5)


async def test_enrich_compound_user_declared_kcal_sums_total(db, sample_user):
    """'Had 300 cal chips and 200 cal soda' → total_kcal=500."""
    item = ExtractedItem(
        type="meal",
        body_text="Had 300 cal chips and 200 cal soda",
        parsed_data={
            "meal_type": "snack",
            "meal_name": "chips and soda",
            "ingredients": [
                {
                    "raw_text": "300 cal chips",
                    "name": "chips_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 300,
                },
                {
                    "raw_text": "200 cal soda",
                    "name": "soda_xyz",
                    "qty": 1,
                    "unit": "serving",
                    "kcal_user_declared": 200,
                },
            ],
            "is_cheat_meal": False,
        },
    )
    enriched = await enrich_meal_extractions(db, sample_user.id, [item], llm=None, usda_api_key="")
    pd = enriched[0].parsed_data

    assert pd["total_kcal"] == pytest.approx(500, abs=0.5)
    assert len(pd["ingredients"]) == 2
    assert all(i["kcal_source"] == "user_declared" for i in pd["ingredients"])
