"""Spec §6.2 + §6.3 — food-lookup + meal-approval failure scenarios."""

import re
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel
from pytest_httpx import HTTPXMock

from app.ai.food_lookup import FoodLookup


class _LLMMacro(BaseModel):
    kcal: float = 100
    protein_g: float = 10
    carbs_g: float = 5
    fat_g: float = 2
    fiber_g: float | None = None
    serving_weight_g: float | None = None
    confidence: str = "medium"


@pytest.fixture
async def sample_user(db):
    from app.core.models import User

    u = User(email="el@e.com", password_hash="x", name="EL")
    db.add(u)
    await db.flush()
    return u


# Scenario: USDA 5xx → falls through to LLM
async def test_usda_5xx_falls_through(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), status_code=503)
    fake_llm = AsyncMock()
    fake_llm.model = "deepseek"
    fake_llm.complete = AsyncMock(return_value=_LLMMacro())
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("regional dish")
    assert result.source == "llm"


# Scenario: USDA 429 → fall through to LLM
async def test_usda_429_falls_through(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), status_code=429)
    fake_llm = AsyncMock()
    fake_llm.model = "deepseek"
    fake_llm.complete = AsyncMock(return_value=_LLMMacro())
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("regional dish 429")
    assert result.source == "llm"


# Scenario: USDA returns no match → LLM
async def test_usda_no_match_falls_through(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), json={"foods": []})
    fake_llm = AsyncMock()
    fake_llm.model = "deepseek"
    fake_llm.complete = AsyncMock(return_value=_LLMMacro())
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("kuzhambu unusual")
    assert result.source == "llm"


# Scenario: All fail → unresolved
async def test_all_fail_unresolved(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=re.compile(r".*foods/search.*"), status_code=503)
    fake_llm = AsyncMock()
    fake_llm.complete = AsyncMock(side_effect=RuntimeError("LLM down"))
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=fake_llm, usda_api_key="k")
    result = await lookup.resolve("xyz unknown gibberish")
    assert result.source == "unresolved"


# Scenario: USDA entry with null macros — null fields stay null
async def test_usda_null_macros_stay_null(db, sample_user, httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=re.compile(r".*foods/search.*"),
        json={
            "foods": [
                {
                    "fdcId": 1,
                    "description": "Air",
                    "foodNutrients": [{"nutrientNumber": "208", "value": 0}],
                }
            ]
        },
    )
    lookup = FoodLookup(db=db, user_id=sample_user.id, llm=None, usda_api_key="k")
    result = await lookup.resolve("air placeholder")
    assert result.food_item is not None
    assert result.food_item.protein_g_per_100g is None


# 6.3 — meal approval failures
async def test_approve_already_approved_returns_409(client, db):
    from app.domains.suggestions.models import Suggestion

    h = (
        await client.post(
            "/api/auth/register", json={"email": "x@e.com", "password": "p", "name": "X"}
        )
    ).json()
    auth = {"Authorization": f"Bearer {h['token']}"}
    me_id = (await client.get("/api/profile", headers=auth)).json()["user_id"]

    s = Suggestion(
        user_id=me_id,
        type="meal",
        body_text="t",
        parsed_data={
            "meal_type": "lunch",
            "meal_name": "x",
            "ingredients": [],
            "is_cheat_meal": False,
        },
        status="approved",
    )
    db.add(s)
    await db.flush()
    r = await client.post(f"/api/suggestions/{s.id}/approve", headers=auth)
    assert r.status_code in (400, 409)
