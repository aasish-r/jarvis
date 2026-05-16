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
            "activity_level": "moderate",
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
