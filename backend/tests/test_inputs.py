import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_input(client, auth_headers):
    res = await client.post(
        "/api/inputs",
        headers=auth_headers,
        json={
            "type": "journal",
            "content": "Today I went to the gym",
            "date": "2026-04-29",
        },
    )
    assert res.status_code == 200
    assert res.json()["type"] == "journal"
    assert res.json()["extraction_status"] == "pending"


async def test_list_inputs(client, auth_headers):
    await client.post(
        "/api/inputs",
        headers=auth_headers,
        json={"type": "journal", "content": "E1", "date": "2026-04-29"},
    )
    res = await client.get("/api/inputs", headers=auth_headers)
    assert len(res.json()) == 1


async def test_get_input(client, auth_headers):
    c = await client.post(
        "/api/inputs",
        headers=auth_headers,
        json={"type": "journal", "content": "E1", "date": "2026-04-29"},
    )
    iid = c.json()["id"]
    res = await client.get(f"/api/inputs/{iid}", headers=auth_headers)
    assert res.status_code == 200


async def test_filter_by_type(client, auth_headers):
    await client.post(
        "/api/inputs",
        headers=auth_headers,
        json={"type": "journal", "content": "E1", "date": "2026-04-29"},
    )
    await client.post(
        "/api/inputs",
        headers=auth_headers,
        json={"type": "telegram", "content": "E2", "date": "2026-04-29"},
    )
    res = await client.get("/api/inputs?type=journal", headers=auth_headers)
    assert len(res.json()) == 1
    assert res.json()[0]["type"] == "journal"


async def test_inputs_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post(
        "/api/inputs", headers=h1, json={"type": "journal", "content": "E1", "date": "2026-04-29"}
    )
    await client.post(
        "/api/inputs", headers=h2, json={"type": "journal", "content": "E2", "date": "2026-04-29"}
    )
    assert len((await client.get("/api/inputs", headers=h1)).json()) == 1
    assert len((await client.get("/api/inputs", headers=h2)).json()) == 1
