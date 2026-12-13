import pytest
from sqlalchemy import func, select

from app.domains.fitness.models import PhysicalFitnessLog


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _count(db, user_id: str | None = None) -> int:
    query = select(func.count()).select_from(PhysicalFitnessLog)
    if user_id is not None:
        query = query.where(PhysicalFitnessLog.user_id == user_id)
    return (await db.execute(query)).scalar_one()


async def test_create_workout_log(client, auth_headers):
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
            "exercise_name": "Bench press",
            "duration_minutes": 60,
            "value": 100.0,
            "unit": "kg",
        },
    )
    assert res.status_code == 200
    assert res.json()["exercise_name"] == "Bench press"


async def test_create_workout_log_declares_fitness_effect(client, auth_headers):
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
            "exercise_name": "Bench press",
            "duration_minutes": 60,
            "value": 100.0,
            "unit": "kg",
        },
    )
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "")
    assert "fitness" in effects.split(",")


async def test_post_weight_endpoint(client, auth_headers):
    res = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"date": "2026-04-29", "weight_kg": 75.5},
    )
    assert res.status_code == 200
    assert res.json()["weight_kg"] == 75.5


async def test_create_pr(client, auth_headers):
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "pr",
            "exercise_name": "Deadlift",
            "value": 180.0,
            "unit": "kg",
            "is_milestone": True,
        },
    )
    assert res.status_code == 200
    assert res.json()["is_milestone"] is True


async def test_list_route_is_gone(client, auth_headers, db):
    await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
            "exercise_name": "Squat",
        },
    )
    # No client lists every log; the unbounded GET /logs was removed (#578).
    assert (await client.get("/api/fitness/logs", headers=auth_headers)).status_code == 405
    assert await _count(db) == 1


async def test_update_confirm(client, auth_headers):
    c = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
        },
    )
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/fitness/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed"


async def test_user_calories_override_persists_and_skips_recompute(client, auth_headers):
    c = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
            "exercise_name": "Run",
            "duration_minutes": 30,
        },
    )
    lid = c.json()["id"]
    # User supplies an explicit calories number — source flips to "user".
    res = await client.patch(
        f"/api/fitness/logs/{lid}",
        headers=auth_headers,
        json={"calories_burned": 555.0},
    )
    assert res.status_code == 200
    assert res.json()["calories_burned"] == 555.0
    assert res.json()["calorie_source"] == "user"

    # A subsequent edit that would normally trigger recompute (duration change)
    # must NOT clobber a user-authored override unless the user resends it.
    res2 = await client.patch(
        f"/api/fitness/logs/{lid}",
        headers=auth_headers,
        json={"duration_minutes": 45, "calories_burned": 555.0},
    )
    assert res2.status_code == 200
    assert res2.json()["calories_burned"] == 555.0
    assert res2.json()["calorie_source"] == "user"


async def test_delete_fitness_log(client, auth_headers, db):
    c = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "log_type": "workout"},
    )
    lid = c.json()["id"]
    res = await client.delete(f"/api/fitness/logs/{lid}", headers=auth_headers)
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert await _count(db) == 0


async def test_fitness_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/fitness/logs", headers=h1, json={"date": "2026-04-29", "log_type": "workout"}
    )
    await client.post(
        "/api/fitness/logs", headers=h2, json={"date": "2026-04-29", "log_type": "workout"}
    )
    assert await _count(db, r1.json()["user"]["id"]) == 1
    assert await _count(db, r2.json()["user"]["id"]) == 1
