import re
from unittest.mock import AsyncMock

from pytest_httpx import HTTPXMock

from app.ai.food_lookup import FoodLookup
from app.domains.foods.models import FoodItem


async def test_local_hit_returns_user_row_first(db, sample_user):
    user_food = FoodItem(
        name="paneer",
        name_normalized="paneer",
        aliases=[],
        kcal_per_100g=200,
        protein_g_per_100g=20,
        carbs_g_per_100g=3,
        fat_g_per_100g=15,
        source="user",
        confidence="high",
        created_by=sample_user.id,
    )
    seed_food = FoodItem(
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
    db.add_all([user_food, seed_food])
    await db.flush()
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="")
    result = await lookup.resolve("paneer")
    assert result.food_item.created_by == sample_user.id
    assert result.source == "user"


async def test_usda_hit_caches_back(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url="https://api.nal.usda.gov/fdc/v1/foods/search?api_key=k&query=quinoa&dataType=Foundation%2CSR%20Legacy&pageSize=1",
        json={
            "foods": [
                {
                    "fdcId": 168917,
                    "description": "Quinoa, cooked",
                    "foodNutrients": [
                        {"nutrientNumber": "208", "value": 120},
                        {"nutrientNumber": "203", "value": 4.4},
                        {"nutrientNumber": "205", "value": 21.3},
                        {"nutrientNumber": "204", "value": 1.9},
                        {"nutrientNumber": "291", "value": 2.8},
                    ],
                }
            ]
        },
    )
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="k")
    result = await lookup.resolve("quinoa")
    assert result.source == "usda"
    assert result.food_item.kcal_per_100g == 120
    # cached back
    from sqlalchemy import select

    rows = (await db.execute(select(FoodItem).where(FoodItem.source == "usda"))).scalars().all()
    assert len(rows) == 1


async def test_llm_fallback_when_usda_misses(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=re.compile(r".*foods/search.*"),
        json={"foods": []},
    )
    fake_llm = AsyncMock()
    fake_llm.model = "fake-model"
    fake_llm.complete = AsyncMock(
        return_value=type(
            "X",
            (),
            {
                "kcal": 250,
                "protein_g": 12,
                "carbs_g": 30,
                "fat_g": 8,
                "fiber_g": 2,
                "confidence": "medium",
            },
        )()
    )
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("paani puri")
    assert result.source == "llm"
    assert result.confidence == "medium"


async def test_unresolved_when_all_fail(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), status_code=500)
    fake_llm = AsyncMock()
    fake_llm.model = "fake-model"
    fake_llm.complete = AsyncMock(side_effect=RuntimeError("LLM down"))
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("xyz_unknown_food")
    assert result.source == "unresolved"
    assert result.food_item is None


async def test_user_created_food_item_returns_high_confidence(db, sample_user):
    """User-created FoodItem (source='user', confidence='high') returns confidence='high' from resolve()."""
    user_food = FoodItem(
        name="my special dal",
        name_normalized="my special dal",
        aliases=[],
        kcal_per_100g=150,
        protein_g_per_100g=9,
        carbs_g_per_100g=20,
        fat_g_per_100g=2,
        source="user",
        confidence="high",
        created_by=sample_user.id,
    )
    db.add(user_food)
    await db.flush()

    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="")
    result = await lookup.resolve("my special dal")
    assert result.confidence == "high"
    assert result.source == "user"
    assert result.food_item.created_by == sample_user.id


async def test_seed_food_item_returns_high_confidence(db, sample_user):
    """Non-user FoodItem (source='seed', confidence='high') returns confidence='high' from resolve()."""
    seed_food = FoodItem(
        name="brown rice",
        name_normalized="brown rice",
        aliases=[],
        kcal_per_100g=111,
        protein_g_per_100g=2.6,
        carbs_g_per_100g=23,
        fat_g_per_100g=0.9,
        source="seed",
        confidence="high",
    )
    db.add(seed_food)
    await db.flush()

    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="")
    result = await lookup.resolve("brown rice")
    assert result.confidence == "high"
    assert result.source == "seed"
