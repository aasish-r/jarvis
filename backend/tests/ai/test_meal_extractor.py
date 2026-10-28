"""Golden-set tests for the meal-only extraction pipeline path.

Mocked LLM runs by default; live runs gated behind ``-m live_api``.
"""

from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.ai.extraction_pipeline import extract_meal_items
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
    {
        "text": "Had 300 cal chips",
        "expected_meal": {
            "ingredient_names": ["chips"],
            "ingredient_kcal_user_declared": [300],
        },
    },
    {
        "text": "ate 200 cal almonds and 150 cal yogurt",
        "expected_meal": {
            "ingredient_names": ["almond", "yogurt"],
            "ingredient_kcal_user_declared": [200, 150],
        },
    },
    {
        "text": "Had 290 cal of salad with paneer, sweet corn and broccoli",
        "expected_meal": {
            "ingredient_names": ["paneer", "sweet corn", "broccoli"],
            "meal_kcal_user_declared": 290,
            # Critical: ingredient-level kcal_user_declared MUST be empty —
            # meal-level kcal goes on the meal, not duplicated onto ingredients,
            # and there must be NO phantom 'salad' ingredient.
            "ingredient_kcal_user_declared": [None, None, None],
        },
    },
]


def _stub_llm_for(case: dict):
    expected = case["expected_meal"]
    kcal_list = expected.get("ingredient_kcal_user_declared") or [None] * len(
        expected["ingredient_names"]
    )
    parsed_data: dict = {
        "meal_type": expected.get("meal_type", "meal"),
        "meal_name": expected.get("meal_name"),
        "consumed_at_time": expected.get("consumed_at_time"),
        "is_cheat_meal": expected.get("is_cheat_meal", False),
        "ingredients": [
            {
                "raw_text": n,
                "name": n,
                "qty": 1,
                "unit": "serving" if k is not None else "piece",
                **({"kcal_user_declared": k} if k is not None else {}),
            }
            for n, k in zip(expected["ingredient_names"], kcal_list, strict=False)
        ],
    }
    if "meal_kcal_user_declared" in expected:
        parsed_data["meal_kcal_user_declared"] = expected["meal_kcal_user_declared"]
    item = ExtractedItem(
        type="meal",
        body_text=case["text"],
        parsed_data=parsed_data,
        confidence=0.9,
    )
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=FullExtractionResult(items=[item]))
    return llm


@pytest.mark.parametrize("case", GOLDEN)
async def test_meal_extractor_mocked(case):
    llm = _stub_llm_for(case)
    items = await extract_meal_items(None, "u1", case["text"], today=date(2026, 5, 15), llm=llm)
    assert items, "meal was dropped by the typed boundary"
    item = items[0]
    names = [i["name"] for i in item.parsed_data["ingredients"]]
    for expected in case["expected_meal"]["ingredient_names"]:
        assert any(expected in n for n in names), f"missing {expected} in {names}"
    if "is_cheat_meal" in case["expected_meal"]:
        assert item.parsed_data["is_cheat_meal"] == case["expected_meal"]["is_cheat_meal"]
    if "ingredient_kcal_user_declared" in case["expected_meal"]:
        actual_kcals = [i.get("kcal_user_declared") for i in item.parsed_data["ingredients"]]
        assert actual_kcals == case["expected_meal"]["ingredient_kcal_user_declared"]
    if "meal_kcal_user_declared" in case["expected_meal"]:
        assert (
            item.parsed_data.get("meal_kcal_user_declared")
            == case["expected_meal"]["meal_kcal_user_declared"]
        )
        # Phantom-parent guard: ingredient names must NOT include the meal name
        # (the LLM should NOT emit a 'salad' ingredient for a "salad with X, Y, Z").
        names_lower = [i["name"].lower() for i in item.parsed_data["ingredients"]]
        assert "salad" not in names_lower, "phantom parent ingredient emitted"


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
    items = await extract_meal_items(None, "u1", case["text"], today=date(2026, 5, 15), llm=llm)
    assert items, "no items extracted"


async def test_meal_extractor_drops_non_meal_items():
    """A nutrition-only run must not materialize tasks the shared prompt allows.

    The generic extractor reuses the same prompt (and its task schema), so the
    meal extractor filters to meal types. A 2026-10-03 journal entry produced
    every task twice because the meal run also returned task items.
    """
    meal = ExtractedItem(
        type="meal", body_text="lunch: dal and rice", parsed_data={}, confidence=0.9
    )
    task = ExtractedItem(
        type="task",
        body_text="Finalise maid",
        parsed_data={"title": "Finalise maid"},
        confidence=0.9,
    )
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=FullExtractionResult(items=[meal, task]))

    items = await extract_meal_items(
        None, "u1", "lunch: dal and rice. Finalise maid", today=date(2026, 5, 15), llm=llm
    )

    assert [item.type for item in items] == ["meal"]
