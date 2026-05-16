import pytest

from app.ai.enrich import enrich_meal_extractions
from app.ai.schemas import ExtractedItem
from app.domains.foods.models import FoodItem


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
