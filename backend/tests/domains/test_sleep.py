import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_sleep_log(client, auth_headers):
    res = await client.post(
        "/api/sleep/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "bed_time": "23:00:00",
            "wake_time": "07:00:00",
            "quality_score": 8,
        },
    )
    assert res.status_code == 200
    assert res.json()["quality_score"] == 8


async def test_create_sleep_with_nap(client, auth_headers):
    res = await client.post(
        "/api/sleep/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "nap_minutes": 30,
        },
    )
    assert res.status_code == 200
    assert res.json()["nap_minutes"] == 30


async def test_list_sleep(client, auth_headers):
    await client.post("/api/sleep/logs", headers=auth_headers, json={"date": "2026-04-29"})
    res = await client.get("/api/sleep/logs", headers=auth_headers)
    assert len(res.json()) == 1


async def test_update_sleep(client, auth_headers):
    c = await client.post("/api/sleep/logs", headers=auth_headers, json={"date": "2026-04-29"})
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/sleep/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_sleep_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post("/api/sleep/logs", headers=h1, json={"date": "2026-04-29"})
    await client.post("/api/sleep/logs", headers=h2, json={"date": "2026-04-29"})
    assert len((await client.get("/api/sleep/logs", headers=h1)).json()) == 1
    assert len((await client.get("/api/sleep/logs", headers=h2)).json()) == 1
