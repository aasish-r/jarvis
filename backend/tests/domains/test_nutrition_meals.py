from datetime import date

import pytest
from sqlalchemy import select

from app.domains.foods.models import MealIngredient
from app.domains.nutrition.service import (
    confirm_meal_with_ingredients,
    update_meal_ingredients,
)


@pytest.fixture
async def sample_user(db):
    from app.core.models import User

    u = User(email="m@e.com", password_hash="x", name="M")
    db.add(u)
    await db.flush()
    return u


async def test_confirm_meal_persists_ingredients_and_totals(db, sample_user):
    parsed = {
        "meal_type": "lunch",
        "meal_name": "paneer bhurji",
        "consumed_at_time": "13:30",
        "ingredients": [
            {
                "raw_text": "200g paneer",
                "name": "paneer",
                "qty": 200,
                "unit": "g",
                "grams_equivalent": 200,
                "kcal": 592,
                "protein_g": 50,
                "carbs_g": 7,
                "fat_g": 42,
                "fiber_g": 0,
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
        "is_cheat_meal": False,
    }
    log = await confirm_meal_with_ingredients(
        db,
        sample_user.id,
        parsed,
        source_id=None,
        log_date=date(2026, 5, 15),
    )
    assert log.total_kcal == 636
    assert log.total_protein_g == 51
    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 2


async def test_update_meal_ingredients_replaces_and_recomputes(db, sample_user):
    parsed = {
        "meal_type": "lunch",
        "meal_name": "paneer bhurji",
        "consumed_at_time": None,
        "ingredients": [
            {
                "raw_text": "200g paneer",
                "name": "paneer",
                "qty": 200,
                "unit": "g",
                "grams_equivalent": 200,
                "kcal": 592,
                "protein_g": 50,
                "carbs_g": 7,
                "fat_g": 42,
                "fiber_g": 0,
                "confidence": "high",
                "source": "seed",
            },
        ],
        "is_cheat_meal": False,
    }
    log = await confirm_meal_with_ingredients(
        db,
        sample_user.id,
        parsed,
        source_id=None,
        log_date=date(2026, 5, 15),
    )
    new_ingredients = [
        {
            "raw_text": "150g paneer",
            "name": "paneer",
            "qty": 150,
            "unit": "g",
            "grams_equivalent": 150,
            "kcal": 444,
            "protein_g": 37,
            "carbs_g": 5,
            "fat_g": 31,
            "fiber_g": 0,
            "confidence": "high",
            "source": "user",
            "user_edited": True,
        },
    ]
    updated = await update_meal_ingredients(db, log, new_ingredients)
    assert updated.total_kcal == 444
    rows = (
        (await db.execute(select(MealIngredient).where(MealIngredient.nutrition_log_id == log.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].user_edited is True


async def test_patch_meal_endpoint_updates_ingredients(client):
    # register + create meal + PATCH ingredients flow
    h = await client.post(
        "/api/auth/register", json={"email": "n@e.com", "password": "p", "name": "N"}
    )
    auth = {"Authorization": f"Bearer {h.json()['token']}"}

    create = await client.post(
        "/api/nutrition/logs",
        headers=auth,
        json={
            "date": "2026-05-15",
            "meal_type": "lunch",
            "description": "test",
            "is_cheat_meal": False,
        },
    )
    meal_id = create.json()["id"]

    r = await client.patch(
        f"/api/fitness/meals/{meal_id}",
        headers=auth,
        json={
            "meal_name": "edited",
            "ingredients": [
                {"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"},
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["meal_name"] == "edited"
    assert len(r.json()["ingredients"]) == 1


async def test_zero_kcal_unresolved_excluded_from_totals(db, sample_user):
    parsed = {
        "meal_type": "snack",
        "meal_name": "mystery",
        "consumed_at_time": None,
        "ingredients": [
            {
                "raw_text": "200g paneer",
                "name": "paneer",
                "qty": 200,
                "unit": "g",
                "grams_equivalent": 200,
                "kcal": 592,
                "protein_g": 50,
                "carbs_g": 7,
                "fat_g": 42,
                "fiber_g": 0,
                "confidence": "high",
                "source": "seed",
            },
            {
                "raw_text": "xyz",
                "name": "xyz",
                "qty": 1,
                "unit": "piece",
                "grams_equivalent": 0,
                "kcal": 0,
                "protein_g": 0,
                "carbs_g": 0,
                "fat_g": 0,
                "fiber_g": None,
                "confidence": "low",
                "source": "unresolved",
            },
        ],
        "is_cheat_meal": False,
    }
    log = await confirm_meal_with_ingredients(
        db,
        sample_user.id,
        parsed,
        source_id=None,
        log_date=date(2026, 5, 15),
    )
    assert log.total_kcal == 592


async def test_meals_read_marks_a_skip_as_skipped(client):
    """`GET /api/fitness/meals` carries `is_skipped`, so a skip is not shown as a
    0 kcal meal (#581: the Health Day card's "Dinner — skipped" and Undo skip)."""
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "skip-read@example.com",
            "password": "pass",  # pragma: allowlist secret
            "name": "S",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}
    day = "2026-12-12"
    skip = await client.post(
        "/api/nutrition/skips", headers=headers, json={"date": day, "meal_type": "dinner"}
    )
    assert skip.status_code == 201, skip.text

    meals = (await client.get("/api/fitness/meals", headers=headers, params={"date": day})).json()[
        "meals"
    ]

    assert [(m["meal_type"], m["is_skipped"]) for m in meals] == [("dinner", True)]
