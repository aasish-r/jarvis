import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "d@e.com", "password": "p", "name": "D"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_dashboard_empty_state(client, auth_headers):
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["weight"] is None
    assert body["kcal"]["consumed"] == 0
    assert body["kcal"]["target"] is None  # profile incomplete
    assert body["kcal"]["protein_g"] == 0
    assert body["kcal"]["carbs_g"] == 0
    assert body["kcal"]["fat_g"] == 0
    assert body["kcal"]["fiber_g"] == 0
    assert body["workout"] is None
    assert body["meals"] == []


async def test_dashboard_after_weight_log(client, auth_headers):
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.4, "date": "2026-05-15"},
    )
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    assert r.json()["weight"]["weight_kg"] == 72.4


async def test_dashboard_with_complete_profile_and_goal(client, auth_headers, db):
    # Set profile
    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={
            "sex_at_birth": "male",
            "birth_year": 1992,
            "height_cm": 178.0,
        },
    )
    # Log weight
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    body = r.json()
    assert body["kcal"]["target"] is not None
    assert body["kcal"]["target"] > 1000
    assert body["kcal"]["consumed"] == 0


async def test_dashboard_cheat_budget_default(client, auth_headers):
    r = await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)
    cb = r.json()["cheat_budget"]
    assert cb["meals_limit"] == 2
    assert cb["workouts_skipped_limit"] == 1


async def test_milestones_unified_feed(client, auth_headers, db):
    from datetime import date

    from app.domains.events.models import GenericEvent
    from app.domains.fitness.models import PhysicalFitnessLog

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]

    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 10),
            log_type="pr",
            exercise_name="Deadlift",
            value=180,
            unit="kg",
            is_milestone=True,
            status="confirmed",
        )
    )
    db.add(
        GenericEvent(
            user_id=me,
            date=date(2026, 5, 11),
            event_type="fitness_milestone",
            title="Fit into old jeans",
            status="confirmed",
        )
    )
    await db.flush()
    r = await client.get("/api/fitness/milestones?limit=10", headers=auth_headers)
    feed = r.json()["milestones"]
    assert len(feed) == 2
    kinds = {m["kind"] for m in feed}
    assert kinds == {"workout", "event"}


async def test_meals_listing_returns_with_ingredients(client, auth_headers):
    # create a meal via nutrition POST
    await client.post(
        "/api/nutrition/logs",
        headers=auth_headers,
        json={
            "date": "2026-05-15",
            "meal_type": "lunch",
            "description": "test",
            "is_cheat_meal": False,
        },
    )
    r = await client.get("/api/fitness/meals?date=2026-05-15", headers=auth_headers)
    assert r.status_code == 200
    assert "meals" in r.json()


async def test_dashboard_kcal_includes_all_macros(client, auth_headers, db):
    from datetime import date

    from app.domains.nutrition.models import NutritionLog

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="lunch",
            description="chicken rice",
            is_cheat_meal=False,
            total_kcal=600.0,
            total_protein_g=40.0,
            total_carbs_g=70.0,
            total_fat_g=15.0,
            total_fiber_g=5.0,
            status="confirmed",
        )
    )
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="dinner",
            description="salmon salad",
            is_cheat_meal=False,
            total_kcal=500.0,
            total_protein_g=35.0,
            total_carbs_g=20.0,
            total_fat_g=25.0,
            total_fiber_g=None,  # missing fiber must not crash sum
            status="confirmed",
        )
    )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    kcal = body["kcal"]
    assert kcal["protein_g"] == 75.0
    assert kcal["carbs_g"] == 90.0
    assert kcal["fat_g"] == 40.0
    assert kcal["fiber_g"] == 5.0  # None coerced to 0 in sum


async def test_dashboard_workout_block_includes_calories_burned(client, auth_headers, db):
    from datetime import date

    from app.domains.fitness.models import PhysicalFitnessLog

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="cardio",
            exercise_name="run",
            duration_minutes=30,
            calories_burned=250.0,
            status="confirmed",
        )
    )
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="strength",
            exercise_name="push-ups",
            duration_minutes=15,
            calories_burned=None,  # missing burn must not crash sum
            status="confirmed",
        )
    )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    w = body["workout"]
    assert w is not None
    assert w["minutes_today"] == 45
    assert w["calories_burned"] == 250.0  # None treated as 0
    assert "run" in w["exercise_names"]


async def test_dashboard_deficit_today_is_net_of_workout_burn(client, auth_headers, db):
    from datetime import date

    from app.domains.fitness.models import PhysicalFitnessLog
    from app.domains.nutrition.models import NutritionLog

    # Profile + weight so target is non-None
    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={"sex_at_birth": "male", "birth_year": 1992, "height_cm": 178.0},
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]

    # Confirmed meal: 1500 kcal consumed
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="lunch",
            description="big lunch",
            total_kcal=1500.0,
            status="confirmed",
        )
    )
    # Pad remaining main meals with skips so deficit gating doesn't suppress the result.
    for mt in ("breakfast", "dinner"):
        db.add(
            NutritionLog(
                user_id=me,
                date=date(2026, 5, 15),
                meal_type=mt,
                description="Skipped",
                total_kcal=0,
                is_skipped=True,
                status="confirmed",
            )
        )
    # Confirmed workout: 300 kcal burned
    db.add(
        PhysicalFitnessLog(
            user_id=me,
            date=date(2026, 5, 15),
            log_type="cardio",
            exercise_name="run",
            duration_minutes=30,
            calories_burned=300.0,
            status="confirmed",
        )
    )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    target = body["kcal"]["target"]
    deficit = body["kcal"]["deficit_today"]
    # deficit_today == (target + 300) - 1500
    assert deficit == round(target + 300 - 1500, 1)


async def test_dashboard_deficit_today_none_when_main_meal_missing(client, auth_headers, db):
    from datetime import date

    from app.domains.nutrition.models import NutritionLog

    # Profile + weight so target would otherwise be non-None
    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={"sex_at_birth": "male", "birth_year": 1992, "height_cm": 178.0},
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]

    # Only breakfast logged; lunch + dinner missing → deficit_today must be None.
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="breakfast",
            description="oats",
            total_kcal=300.0,
            status="confirmed",
        )
    )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    assert body["kcal"]["target"] is not None
    assert body["kcal"]["deficit_today"] is None


async def test_dashboard_deficit_today_set_with_skips_and_meals_expose_is_skipped(
    client, auth_headers, db
):
    from datetime import date

    from app.domains.nutrition.models import NutritionLog

    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={"sex_at_birth": "male", "birth_year": 1992, "height_cm": 178.0},
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )

    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]

    # Two skipped main meals + one logged main meal → fully tracked day.
    for mt in ("breakfast", "lunch"):
        db.add(
            NutritionLog(
                user_id=me,
                date=date(2026, 5, 15),
                meal_type=mt,
                description="Skipped",
                total_kcal=0,
                is_skipped=True,
                status="confirmed",
            )
        )
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 15),
            meal_type="dinner",
            description="salmon",
            total_kcal=600.0,
            status="confirmed",
        )
    )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    assert body["kcal"]["deficit_today"] is not None
    skip_rows = [m for m in body["meals"] if m["is_skipped"]]
    assert len(skip_rows) == 2
    assert {m["meal_type"] for m in skip_rows} == {"breakfast", "lunch"}


async def test_dashboard_deficit_week_cum_excludes_incomplete_days(client, auth_headers, db):
    from datetime import date

    from app.domains.nutrition.models import NutritionLog

    await client.put(
        "/api/profile",
        headers=auth_headers,
        json={"sex_at_birth": "male", "birth_year": 1992, "height_cm": 178.0},
    )
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 80.0, "date": "2026-05-15"},
    )
    me = (await client.get("/api/profile", headers=auth_headers)).json()["user_id"]

    # Week of 2026-05-11 (Mon) ... 2026-05-17 (Sun). Use day=2026-05-15 (Fri).
    # Day A = 2026-05-12: only breakfast logged (incomplete) — must NOT contribute.
    db.add(
        NutritionLog(
            user_id=me,
            date=date(2026, 5, 12),
            meal_type="breakfast",
            description="x",
            total_kcal=400.0,
            status="confirmed",
        )
    )
    # Day B = 2026-05-15 (today): all 3 main meals tracked (logged) — contributes.
    for mt, kcal in (("breakfast", 400.0), ("lunch", 600.0), ("dinner", 500.0)):
        db.add(
            NutritionLog(
                user_id=me,
                date=date(2026, 5, 15),
                meal_type=mt,
                description=mt,
                total_kcal=kcal,
                status="confirmed",
            )
        )
    await db.flush()

    body = (await client.get("/api/fitness/dashboard?date=2026-05-15", headers=auth_headers)).json()
    target = body["kcal"]["target"]
    assert target is not None
    # Only Day B (1500 eaten) contributes → deficit_week_cum == target - 1500.
    assert body["kcal"]["deficit_week_cum"] == round(target - 1500, 1)
