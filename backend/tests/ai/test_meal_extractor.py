"""Golden-set tests for MealExtractor.

Mocked LLM runs by default; live runs gated behind ``-m live_api``.
"""

from unittest.mock import AsyncMock

import pytest

from app.ai.extractors.meal import MealExtractor
from app.ai.schemas import ExtractedItem, FullExtractionResult

GOLDEN = [
    {
        "text": "had paneer bhurji with 200g paneer, 1 onion, 1 tbsp oil for lunch",
        "expected_meal": {
            "meal_type": "lunch",
            "meal_name": "paneer bhurji",
            "ingredient_names": ["paneer", "onion", "oil"],
        },
    },
    {
        "text": "breakfast was 2 idlis and sambhar",
        "expected_meal": {
            "meal_type": "breakfast",
            "meal_name": "idli sambhar",
            "ingredient_names": ["idli", "sambhar"],
        },
    },
    {
        "text": "dinner: 2 rotis and dal, ate at 9:30",
        "expected_meal": {
            "meal_type": "dinner",
            "consumed_at_time": "21:30",
            "ingredient_names": ["roti", "dal"],
        },
    },
    {
        "text": "cheat meal: pizza tonight",
        "expected_meal": {
            "is_cheat_meal": True,
            "ingredient_names": ["pizza"],
        },
    },
    {
        "text": "ate a banana and oats for breakfast",
        "expected_meal": {
            "meal_type": "breakfast",
            "ingredient_names": ["banana", "oats"],
        },
    },
    {
        "text": "snack: handful of almonds and 1 apple",
        "expected_meal": {
            "meal_type": "snack",
            "ingredient_names": ["almonds", "apple"],
        },
    },
    {
        "text": "lunch — 100g chicken breast, 1 cup rice, salad",
        "expected_meal": {
            "meal_type": "lunch",
            "ingredient_names": ["chicken", "rice", "salad"],
        },
    },
    {
        "text": "dinner: bowl of khichdi with ghee",
        "expected_meal": {
            "meal_type": "dinner",
            "meal_name": "khichdi",
            "ingredient_names": ["khichdi", "ghee"],
        },
    },
    {
        "text": "post-workout protein shake with milk and banana",
        "expected_meal": {
            "ingredient_names": ["protein", "milk", "banana"],
        },
    },
    {
        "text": "lunch was 2 dosas with chutney",
        "expected_meal": {
            "meal_type": "lunch",
            "ingredient_names": ["dosa", "chutney"],
        },
    },
]


def _stub_llm_for(case: dict):
    item = ExtractedItem(
        type="meal",
        body_text=case["text"],
        parsed_data={
            "meal_type": case["expected_meal"].get("meal_type", "meal"),
            "meal_name": case["expected_meal"].get("meal_name"),
            "consumed_at_time": case["expected_meal"].get("consumed_at_time"),
            "is_cheat_meal": case["expected_meal"].get("is_cheat_meal", False),
            "ingredients": [
                {"raw_text": n, "name": n, "qty": 1, "unit": "piece"}
                for n in case["expected_meal"]["ingredient_names"]
            ],
        },
    )
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=FullExtractionResult(items=[item]))
    return llm


@pytest.mark.parametrize("case", GOLDEN)
async def test_meal_extractor_mocked(case):
    llm = _stub_llm_for(case)
    extractor = MealExtractor(llm)
    out = await extractor.extract(case["text"])
    item = out.items[0]
    names = [i["name"] for i in item.parsed_data["ingredients"]]
    for expected in case["expected_meal"]["ingredient_names"]:
        assert any(expected in n for n in names), f"missing {expected} in {names}"
    if "is_cheat_meal" in case["expected_meal"]:
        assert item.parsed_data["is_cheat_meal"] == case["expected_meal"]["is_cheat_meal"]


@pytest.mark.live_api
@pytest.mark.parametrize("case", GOLDEN)
async def test_meal_extractor_live(case):
    """Opt-in live LLM run. Skipped unless `pytest -m live_api`."""
    pytest.importorskip("litellm")
    from app.ai.llm import LiteLLMClient
    from app.config import settings

    if not settings.llm_api_key:
        pytest.skip("LLM_API_KEY not set")
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    extractor = MealExtractor(llm)
    out = await extractor.extract(case["text"])
    assert out.items, "no items extracted"
