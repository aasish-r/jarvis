import pytest


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "goalstatus@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_set_goal_inactive(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Learn music", "category": "personal"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "inactive"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "inactive"


async def test_reactivate_goal(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Learn driving", "category": "personal"}
    )
    goal_id = goal.json()["id"]

    await client.patch(f"/api/goals/{goal_id}/status", headers=headers, json={"status": "inactive"})
    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "active"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "active"


async def test_complete_goal(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Ship MVP", "category": "projects"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "completed"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert res.json()["finished_at"] is not None


async def test_invalid_status_rejected(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Test", "category": "test"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "invalid"}
    )
    assert res.status_code == 422


async def test_list_goals_includes_inactive(client, auth_and_user):
    headers, _ = auth_and_user
    await client.post("/api/goals", headers=headers, json={"name": "Active goal", "category": "a"})
    g2 = await client.post(
        "/api/goals", headers=headers, json={"name": "Inactive goal", "category": "b"}
    )
    await client.patch(
        f"/api/goals/{g2.json()['id']}/status", headers=headers, json={"status": "inactive"}
    )

    res = await client.get("/api/goals", headers=headers)
    assert len(res.json()) == 2
    statuses = {g["status"] for g in res.json()}
    assert "active" in statuses
    assert "inactive" in statuses


async def test_generic_patch_cannot_change_status(client, auth_and_user):
    """Status has one path (the status endpoint); PATCH /goals/{id} ignores it."""
    headers, _ = auth_and_user
    goal = await client.post("/api/goals", headers=headers, json={"name": "T", "category": "t"})
    goal_id = goal.json()["id"]
    await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "completed"}
    )

    res = await client.patch(
        f"/api/goals/{goal_id}", headers=headers, json={"status": "active", "name": "T2"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "T2"
    assert res.json()["status"] == "completed"
    assert res.json()["finished_at"] is not None
