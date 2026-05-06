import pytest


@pytest.fixture
async def auth(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "why@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_goal_with_why(client, auth):
    res = await client.post(
        "/api/goals",
        json={"name": "Run a marathon", "why": "I turn 35 next year"},
        headers=auth,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["why"] == "I turn 35 next year"


async def test_create_goal_without_why_defaults_to_empty(client, auth):
    res = await client.post("/api/goals", json={"name": "Learn piano"}, headers=auth)
    assert res.status_code == 200
    assert res.json()["why"] == ""


async def test_patch_goal_why_only(client, auth):
    created = await client.post(
        "/api/goals",
        json={"name": "Ship MVP", "description": "build v1"},
        headers=auth,
    )
    goal_id = created.json()["id"]
    patched = await client.patch(
        f"/api/goals/{goal_id}",
        json={"why": "because users are waiting"},
        headers=auth,
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["why"] == "because users are waiting"
    assert body["name"] == "Ship MVP"
    assert body["description"] == "build v1"
