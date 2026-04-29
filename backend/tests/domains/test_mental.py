import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_focus_session(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "focus",
            "duration_minutes": 45,
            "flow_state": True,
        },
    )
    assert res.status_code == 200
    assert res.json()["flow_state"] is True


async def test_create_meditation(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "meditation",
            "duration_minutes": 15,
        },
    )
    assert res.json()["session_type"] == "meditation"


async def test_create_mood_entry(client, auth_headers):
    res = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "session_type": "mood",
            "mood_score": 7,
            "energy_level": 8,
        },
    )
    assert res.json()["mood_score"] == 7


async def test_list_mental(client, auth_headers):
    await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "session_type": "focus"},
    )
    res = await client.get("/api/mental/logs", headers=auth_headers)
    assert len(res.json()) == 1


async def test_update_mental(client, auth_headers):
    c = await client.post(
        "/api/mental/logs",
        headers=auth_headers,
        json={"date": "2026-04-29", "session_type": "focus"},
    )
    lid = c.json()["id"]
    res = await client.patch(
        f"/api/mental/logs/{lid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_mental_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/mental/logs", headers=h1, json={"date": "2026-04-29", "session_type": "focus"}
    )
    await client.post(
        "/api/mental/logs", headers=h2, json={"date": "2026-04-29", "session_type": "focus"}
    )
    assert len((await client.get("/api/mental/logs", headers=h1)).json()) == 1
    assert len((await client.get("/api/mental/logs", headers=h2)).json()) == 1
