"""LLM-mocked coverage for SPEC-3 cardinal acceptance — Phase 4.

Falsifiable contract: when the LLM emits a portion-shaped response per the
prompt grammar, the extractor deserializes it into ExtractedNutrition with
consumed_g and ingredients intact. Regression guard for the dead-letter path
where Pydantic v2 strips extras (consumed_fraction).
"""

import pytest

from app.ai.schemas import ExtractedNutrition


@pytest.mark.asyncio
async def test_meal_extractor_emits_consumed_g_for_cardinal_input():
    """The salad-of-paneer cardinal input → 4 ingredients + consumed_g=250."""
    stub_response = {
        "meal_type": "dinner",
        "meal_name": "salad",
        "consumed_g": 250.0,
        "ingredients": [
            {"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"},
            {"raw_text": "200g sweet corn", "name": "sweet corn", "qty": 200, "unit": "g"},
            {"raw_text": "100g broccoli", "name": "broccoli", "qty": 100, "unit": "g"},
            {
                "raw_text": "6 sprays oil",
                "name": "oil",
                "qty": 6,
                "unit": "spray",
                "grams_per_unit": 0.5,
            },
        ],
    }
    # Validate the SCHEMA round-trips this shape. The full extractor pipeline
    # calls more (see extractors/meal.py) — this is a focused contract test on
    # the boundary between LLM JSON and our Pydantic model.
    extracted = ExtractedNutrition.model_validate(stub_response)
    assert extracted.consumed_g == 250.0
    assert extracted.prepared_total_g is None  # LLM never sets this (D-07)
    assert len(extracted.ingredients) == 4
    names = [i.name for i in extracted.ingredients]
    assert names == ["paneer", "sweet corn", "broccoli", "oil"]
    # Ingredient qtys are PREPARED — not scaled.
    assert extracted.ingredients[0].qty == 200  # paneer
    assert extracted.ingredients[3].qty == 6  # oil sprays
    assert extracted.ingredients[3].grams_per_unit == 0.5


@pytest.mark.asyncio
async def test_meal_extractor_preserves_consumed_fraction():
    """When LLM emits consumed_fraction (named-fraction form), Pydantic must
    keep it on the model so enrichment can resolve it into consumed_g."""
    stub_response = {
        "meal_type": "lunch",
        "meal_name": "salad",
        "consumed_fraction": 0.5,
        "ingredients": [
            {
                "raw_text": "the salad I made",
                "name": "salad",
                "qty": 1,
                "unit": "serving",
            },
        ],
    }
    extracted = ExtractedNutrition.model_validate(stub_response)
    assert extracted.consumed_fraction == 0.5
    assert extracted.consumed_g is None  # LLM emits one OR the other
