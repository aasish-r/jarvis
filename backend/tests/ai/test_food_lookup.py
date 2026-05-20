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
                "serving_weight_g": None,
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


async def test_local_lookup_matches_alias_in_multi_alias_seed(db, sample_user):
    """Lookup by an alias must hit a seed row even when it carries multiple aliases.

    Reproduces the prod bug where `2 chapati` resolved to an LLM-fabricated row
    (serving_weight_g=100, default) instead of `roti, wheat` (serving_weight_g=40),
    inflating 2 chapatis to 200 g / 550 kcal.

    Root cause: `FoodItem.aliases.contains([norm])` compiles to
    `aliases LIKE '%' || '["chapati"]' || '%'` on SQLite-JSON. The stored value
    `'["chapati", "phulka"]'` (note the comma+space) does NOT contain the
    substring `["chapati"]`, so multi-alias seed rows are invisible to lookup.
    """
    seed = FoodItem(
        name="roti, wheat",
        name_normalized="roti wheat",
        aliases=["chapati", "phulka"],
        serving_weight_g=40,
        kcal_per_100g=297,
        protein_g_per_100g=11,
        carbs_g_per_100g=56,
        fat_g_per_100g=4,
        source="seed",
        confidence="high",
    )
    db.add(seed)
    await db.flush()

    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="")
    result = await lookup.resolve("chapati")
    assert result.source == "seed", f"expected seed hit via alias, got source={result.source}"
    assert result.food_item is not None
    assert result.food_item.name_normalized == "roti wheat"
    assert result.food_item.serving_weight_g == 40


async def test_llm_lookup_writes_serving_weight_or_null_no_default(
    db, sample_user, httpx_mock: HTTPXMock
):
    """LLM-fabricated FoodItem must use the model's stated serving_weight_g
    (or NULL if absent) — never the old `nullable=False, default=100` value.

    Regression for prod 2026-05-20 bug where every LLM-created food got 100g
    serving weight, inflating per-piece portion math (2 chapati -> 200g)."""
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), json={"foods": []})
    fake_llm = AsyncMock()
    fake_llm.model = "fake-model"
    fake_llm.complete = AsyncMock(
        return_value=type(
            "X",
            (),
            {
                "kcal": 297,
                "protein_g": 11,
                "carbs_g": 56,
                "fat_g": 4,
                "fiber_g": 8,
                "serving_weight_g": 40,  # one chapati ~ 40g
                "confidence": "medium",
            },
        )()
    )
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("chapati")
    assert result.source == "llm"
    assert result.food_item.serving_weight_g == 40, (
        "LLM serving_weight_g must propagate to FoodItem, not get clobbered by old default=100"
    )


async def test_llm_lookup_serving_weight_null_when_no_natural_piece(
    db, sample_user, httpx_mock: HTTPXMock
):
    """LLM is instructed to return serving_weight_g=None for foods with no
    natural piece-shape (rice, dal, milk). The FoodItem must persist None,
    so downstream `qty * piece -> grams` for these foods fails loud."""
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), json={"foods": []})
    fake_llm = AsyncMock()
    fake_llm.model = "fake-model"
    fake_llm.complete = AsyncMock(
        return_value=type(
            "X",
            (),
            {
                "kcal": 130,
                "protein_g": 2.7,
                "carbs_g": 28,
                "fat_g": 0.3,
                "fiber_g": 0.4,
                "serving_weight_g": None,  # rice has no natural single-piece serving
                "confidence": "medium",
            },
        )()
    )
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("white rice cooked")
    assert result.source == "llm"
    assert result.food_item.serving_weight_g is None


async def test_local_lookup_alias_beats_llm_duplicate(db, sample_user):
    """When a seed row's alias matches AND a stale LLM duplicate exists, prefer seed.

    Mirrors current prod state: `roti, wheat` (seed, alias=["chapati","phulka"],
    serving_weight_g=40) coexists with `chapati` (llm, serving_weight_g=100).
    The lookup must return the seed row so portion math stays correct.
    """
    seed = FoodItem(
        name="roti, wheat",
        name_normalized="roti wheat",
        aliases=["chapati", "phulka"],
        serving_weight_g=40,
        kcal_per_100g=297,
        source="seed",
        confidence="high",
    )
    llm_dup = FoodItem(
        name="chapati",
        name_normalized="chapati",
        aliases=[],
        serving_weight_g=100,
        kcal_per_100g=275,
        source="llm",
        confidence="medium",
    )
    db.add_all([seed, llm_dup])
    await db.flush()

    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="")
    result = await lookup.resolve("chapati")
    assert result.food_item is not None
    assert result.food_item.source == "seed"
    assert result.food_item.serving_weight_g == 40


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
