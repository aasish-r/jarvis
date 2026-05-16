import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "w@e.com", "password": "p", "name": "W"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_post_weight_creates_log(client, auth_headers):
    r = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.4, "date": "2026-05-15"},
    )
    assert r.status_code == 200
    assert r.json()["weight_kg"] == 72.4
    assert r.json()["status"] == "confirmed"


async def test_post_weight_upserts_same_day(client, auth_headers):
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.4, "date": "2026-05-15"},
    )
    r = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.6, "date": "2026-05-15"},
    )
    assert r.status_code == 200
    assert r.json()["weight_kg"] == 72.6


async def test_post_weight_invalid_range(client, auth_headers):
    r = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 5, "date": "2026-05-15"},
    )
    assert r.status_code == 422
    assert r.json()["error"] == "validation_error"


async def test_second_weight_same_day_upserts(client, auth_headers):
    await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.4, "date": "2026-05-15"},
    )
    r = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 72.7, "date": "2026-05-15"},
    )
    assert r.status_code == 200
    assert r.json()["weight_kg"] == 72.7


async def test_weight_above_300_rejected(client, auth_headers):
    r = await client.post(
        "/api/fitness/weight",
        headers=auth_headers,
        json={"weight_kg": 350, "date": "2026-05-15"},
    )
    assert r.status_code == 422
