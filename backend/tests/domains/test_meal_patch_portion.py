"""Phase 4 portion-math route-layer tests.

Verifies the SPEC-7 acceptance verbatim ("PATCH consumed_g=506 doubles
total_kcal") and the read-side surfacing of portion fields. The service
layer is exercised via the HTTP boundary so the contract Plan 04-04 calls
is locked end-to-end.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.domains.foods.models import MealIngredient
from app.domains.nutrition.service import confirm_meal_with_ingredients


@pytest.fixture
async def auth(client):
    """Register a user via the API and return id + auth headers."""
    res = await client.post(
        "/api/auth/register",
        json={"email": "p@e.com", "password": "p", "name": "P"},
    )
    body = res.json()
    return {
        "user_id": body["user"]["id"],
        "headers": {"Authorization": f"Bearer {body['token']}"},
    }


def _scaled_salad_ingredients():
    """Pre-scaled ingredient rows for a 250g-of-506g portion (~363 kcal total)."""
    ratio = 250 / 506
    return [
        {
            "raw_text": "200g paneer",
            "name": "paneer",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": round(530 * ratio, 1),
            "protein_g": round(36 * ratio, 1),
            "carbs_g": round(4 * ratio, 1),
            "fat_g": round(42 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "200g sweet corn",
            "name": "sweet corn",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": round(172 * ratio, 1),
            "protein_g": round(6.4 * ratio, 1),
            "carbs_g": round(38 * ratio, 1),
            "fat_g": round(2.4 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "100g broccoli",
            "name": "broccoli",
            "qty": 100,
            "unit": "g",
            "grams_equivalent": 100,
            "kcal": round(34 * ratio, 1),
            "protein_g": round(2.8 * ratio, 1),
            "carbs_g": round(7 * ratio, 1),
            "fat_g": round(0.4 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "6 sprays oil",
            "name": "oil",
            "qty": 6,
            "unit": "spray",
            "grams_equivalent": 3,
            "kcal": round(26.5 * ratio, 1),
            "protein_g": 0,
            "carbs_g": 0,
            "fat_g": round(3 * ratio, 1),
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
    ]


def _recipe_view_salad_ingredients():
    """Unscaled ingredient dicts (recipe view — what frontend sends in PATCH body)."""
    return [
        {
            "raw_text": "200g paneer",
            "name": "paneer",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": 530,
            "protein_g": 36,
            "carbs_g": 4,
            "fat_g": 42,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "200g sweet corn",
            "name": "sweet corn",
            "qty": 200,
            "unit": "g",
            "grams_equivalent": 200,
            "kcal": 172,
            "protein_g": 6.4,
            "carbs_g": 38,
            "fat_g": 2.4,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "100g broccoli",
            "name": "broccoli",
            "qty": 100,
            "unit": "g",
            "grams_equivalent": 100,
            "kcal": 34,
            "protein_g": 2.8,
            "carbs_g": 7,
            "fat_g": 0.4,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
        {
            "raw_text": "6 sprays oil",
            "name": "oil",
            "qty": 6,
            "unit": "spray",
            "grams_equivalent": 3,
            "kcal": 26.5,
            "protein_g": 0,
            "carbs_g": 0,
            "fat_g": 3,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
    ]


async def _seed_portioned_meal(db, user_id, today):
    parsed = {
        "meal_type": "dinner",
        "meal_name": "salad",
        "prepared_total_g": 506.0,
        "consumed_g": 250.0,
        "ingredients": _scaled_salad_ingredients(),
    }
    return await confirm_meal_with_ingredients(db, user_id, parsed, source_id=None, log_date=today)


async def test_patch_meal_consumed_g_full_portion_doubles_total(client, db, auth):
    """SPEC-7 acceptance verbatim: PATCH consumed_g=506 (full portion) doubles total_kcal."""
    today = date.today()
    log = await _seed_portioned_meal(db, auth["user_id"], today)
    original_total = log.total_kcal
    assert original_total is not None

    res = await client.patch(
        f"/api/fitness/meals/{log.id}",
        headers=auth["headers"],
        json={
            "prepared_total_g": 506,
            "consumed_g": 506,
            "ingredients": _recipe_view_salad_ingredients(),
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["consumed_g"] == 506
    assert body["prepared_total_g"] == 506
    # Going from 250→506 doubles the persisted total.
    assert abs(body["total_kcal"] - 2 * original_total) / original_total < 0.05

    # Each ingredient kcal in the response equals its recipe-view value (ratio=1.0).
    by_name = {i["name"]: i for i in body["ingredients"]}
    for src in _recipe_view_salad_ingredients():
        assert abs(by_name[src["name"]]["kcal"] - src["kcal"]) < 0.5

    # Phase 1 invariant: sum(ingredient.kcal) == total_kcal (within rounding).
    sum_ing = sum(i["kcal"] for i in body["ingredients"])
    assert abs(sum_ing - body["total_kcal"]) < 0.5


async def test_patch_meal_portion_only_updates_total(client, db, auth):
    """Case C via the route: portion-only PATCH (no ingredients in body)."""
    today = date.today()
    log = await _seed_portioned_meal(db, auth["user_id"], today)
    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    kcal_before = {r.name: r.kcal for r in rows}
    original_total = log.total_kcal

    res = await client.patch(
        f"/api/fitness/meals/{log.id}",
        headers=auth["headers"],
        json={"consumed_g": 125},
    )
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["consumed_g"] == 125
    assert body["prepared_total_g"] == 506
    assert abs(body["total_kcal"] - original_total / 2) / original_total < 0.05

    # Each persisted ingredient kcal is roughly half its prior value.
    for ing in body["ingredients"]:
        assert abs(ing["kcal"] - kcal_before[ing["name"]] / 2) < 0.5


async def test_patch_meal_ingredients_only_no_rescale(client, db, auth):
    """Regression: legacy meal (no portion fields) PATCH'd with ingredients only — no scaling applied."""
    today = date.today()
    parsed = {
        "meal_type": "lunch",
        "meal_name": "paneer bhurji",
        "ingredients": [
            {
                "raw_text": "200g paneer",
                "name": "paneer",
                "qty": 200,
                "unit": "g",
                "grams_equivalent": 200,
                "kcal": 530,
                "protein_g": 36,
                "carbs_g": 4,
                "fat_g": 42,
                "fiber_g": None,
                "confidence": "high",
                "source": "seed",
            },
            {
                "raw_text": "1 onion",
                "name": "onion",
                "qty": 1,
                "unit": "piece",
                "grams_equivalent": 110,
                "kcal": 44,
                "protein_g": 1,
                "carbs_g": 10,
                "fat_g": 0,
                "fiber_g": 1,
                "confidence": "high",
                "source": "seed",
            },
        ],
    }
    log = await confirm_meal_with_ingredients(
        db, auth["user_id"], parsed, source_id=None, log_date=today
    )
    assert log.prepared_total_g is None
    assert log.consumed_g is None

    new_ingredients = [
        {
            "raw_text": "150g paneer",
            "name": "paneer",
            "qty": 150,
            "unit": "g",
            "grams_equivalent": 150,
            "kcal": 397.5,
            "protein_g": 27,
            "carbs_g": 3,
            "fat_g": 31.5,
            "fiber_g": None,
            "confidence": "high",
            "source": "seed",
        },
    ]
    res = await client.patch(
        f"/api/fitness/meals/{log.id}",
        headers=auth["headers"],
        json={"ingredients": new_ingredients},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["prepared_total_g"] is None
    assert body["consumed_g"] is None
    # No scaling applied (Case A semantics — ratio is None because portion fields
    # are still None on the log; update_meal_ingredients writes the input verbatim).
    assert abs(body["total_kcal"] - 397.5) < 0.5


async def test_get_meal_includes_portion_fields_in_response(client, db, auth):
    """_serialize_meal must surface prepared_total_g + consumed_g on read."""
    today = date.today()
    await _seed_portioned_meal(db, auth["user_id"], today)

    res = await client.get(
        "/api/fitness/meals",
        headers=auth["headers"],
        params={"date": today.isoformat()},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["meals"]) == 1
    meal = body["meals"][0]
    assert meal["prepared_total_g"] == 506
    assert meal["consumed_g"] == 250
