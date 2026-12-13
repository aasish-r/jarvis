import pytest


@pytest.fixture
async def auth_and_goal(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Build Jarvis", "category": "projects"},
    )
    return headers, goal_res.json()["id"]


async def test_list_progress_empty(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    res = await client.get(f"/api/goals/{goal_id}/progress", headers=headers)
    assert res.status_code == 200
    assert res.json() == []


async def test_create_progress(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    res = await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Made lovely progress today", "date": "2026-05-02"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["note"] == "Made lovely progress today"
    assert "sentiment" not in data
    assert data["goal_id"] == goal_id


async def test_create_progress_ignores_an_old_clients_sentiment(client, auth_and_goal):
    """A progress note carries no mood; an old client still sending one is not refused."""
    headers, goal_id = auth_and_goal
    res = await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Old app note", "date": "2026-05-02"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["note"] == "Old app note"
    assert "sentiment" not in res.json()


async def test_list_progress_returns_entries(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Good day", "date": "2026-05-01"},
    )
    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Great day", "date": "2026-05-02"},
    )
    res = await client.get(f"/api/goals/{goal_id}/progress", headers=headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_progress_user_scoped(client):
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

    g1 = await client.post("/api/goals", headers=h1, json={"name": "G1", "category": "c"})
    goal_id = g1.json()["id"]

    await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=h1,
        json={"note": "Progress", "date": "2026-05-02"},
    )

    res = await client.get(f"/api/goals/{goal_id}/progress", headers=h2)
    assert res.status_code == 404


# ---- Declared effects ----


async def test_create_progress_declares_goals_and_progress_effects(client, auth_and_goal):
    headers, goal_id = auth_and_goal
    res = await client.post(
        f"/api/goals/{goal_id}/progress",
        headers=headers,
        json={"note": "Made lovely progress today", "date": "2026-05-02"},
    )
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "").split(",")
    assert "goals" in effects
    assert "progress" in effects
