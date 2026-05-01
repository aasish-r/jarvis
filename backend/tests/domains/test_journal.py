import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_save_creates_entry(client, auth_headers):
    res = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Had a good day today."},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["input_source_id"] is not None
    assert data["saved_at"] is not None


async def test_save_upserts_same_date(client, auth_headers):
    r1 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "First draft."},
    )
    r2 = await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Updated draft."},
    )
    assert r1.json()["input_source_id"] == r2.json()["input_source_id"]


async def test_get_entry(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Today was productive."},
    )
    res = await client.get("/api/journal/2026-05-01", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["text"] == "Today was productive."
    assert res.json()["date"] == "2026-05-01"
    assert res.json()["extraction_status"] == "pending"


async def test_get_entry_not_found(client, auth_headers):
    res = await client.get("/api/journal/2026-01-01", headers=auth_headers)
    assert res.status_code == 404


async def test_list_recent(client, auth_headers):
    await client.put(
        "/api/journal/2026-05-01",
        headers=auth_headers,
        json={"text": "Day 1"},
    )
    await client.put(
        "/api/journal/2026-05-02",
        headers=auth_headers,
        json={"text": "Day 2"},
    )
    await client.put(
        "/api/journal/2026-05-03",
        headers=auth_headers,
        json={"text": "Day 3"},
    )
    res = await client.get("/api/journal/recent?days=2", headers=auth_headers)
    assert res.status_code == 200
    entries = res.json()
    assert len(entries) == 2
    assert entries[0]["date"] == "2026-05-03"
    assert entries[1]["date"] == "2026-05-02"


async def test_journal_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1 journal"})
    await client.put("/api/journal/2026-05-01", headers=h2, json={"text": "U2 journal"})

    e1 = await client.get("/api/journal/2026-05-01", headers=h1)
    e2 = await client.get("/api/journal/2026-05-01", headers=h2)
    assert e1.json()["text"] == "U1 journal"
    assert e2.json()["text"] == "U2 journal"
