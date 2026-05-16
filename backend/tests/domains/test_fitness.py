import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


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


async def test_create_weight_log(client, auth_headers):
    res = await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "weight",
            "body_weight_kg": 75.5,
        },
    )
    assert res.status_code == 200
    assert res.json()["body_weight_kg"] == 75.5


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


async def test_list_logs(client, auth_headers):
    await client.post(
        "/api/fitness/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "log_type": "workout",
            "exercise_name": "Squat",
        },
    )
    res = await client.get("/api/fitness/logs", headers=auth_headers)
    assert res.status_code == 200
    assert len(res.json()) == 1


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


async def test_fitness_user_scoped(client):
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
    assert len((await client.get("/api/fitness/logs", headers=h1)).json()) == 1
    assert len((await client.get("/api/fitness/logs", headers=h2)).json()) == 1
