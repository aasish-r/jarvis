import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_event_with_data(client, auth_headers):
    res = await client.post(
        "/api/events",
        headers=auth_headers,
        json={
            "date": "2026-04-29",
            "event_type": "milestone",
            "title": "Got promoted",
            "category": "career",
            "data": {"level": "senior", "raise_pct": 15},
        },
    )
    assert res.status_code == 200
    assert res.json()["data"]["level"] == "senior"


async def test_list_events(client, auth_headers):
    await client.post(
        "/api/events",
        headers=auth_headers,
        json={"date": "2026-04-29", "event_type": "note", "title": "T"},
    )
    res = await client.get("/api/events", headers=auth_headers)
    assert len(res.json()) == 1


async def test_update_event(client, auth_headers):
    c = await client.post(
        "/api/events",
        headers=auth_headers,
        json={"date": "2026-04-29", "event_type": "note", "title": "T"},
    )
    eid = c.json()["id"]
    res = await client.patch(
        f"/api/events/{eid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.json()["status"] == "confirmed"


async def test_delete_event(client, auth_headers):
    c = await client.post(
        "/api/events",
        headers=auth_headers,
        json={"date": "2026-04-29", "event_type": "note", "title": "T"},
    )
    eid = c.json()["id"]
    res = await client.delete(f"/api/events/{eid}", headers=auth_headers)
    assert res.status_code == 200


async def test_events_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/events", headers=h1, json={"date": "2026-04-29", "event_type": "n", "title": "A"}
    )
    await client.post(
        "/api/events", headers=h2, json={"date": "2026-04-29", "event_type": "n", "title": "B"}
    )
    assert len((await client.get("/api/events", headers=h1)).json()) == 1
    assert len((await client.get("/api/events", headers=h2)).json()) == 1
