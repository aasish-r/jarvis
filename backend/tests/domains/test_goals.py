import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def test_create_goal(client, auth_headers):
    response = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={
            "name": "Run a marathon",
            "category": "fitness",
            "target_value": 42.2,
            "target_unit": "km",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Run a marathon"
    assert data["status"] == "active"
    assert data["current_value"] == 0.0


async def test_create_goal_uses_schema_defaults(client, auth_headers):
    response = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Default goal"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["category"] == "general"
    assert data["life_area"] == "personal"
    assert data["parent_goal_id"] is None


async def test_create_goal_includes_life_area_and_parent_goal_id(client, auth_headers):
    parent = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Build the business", "category": "career", "life_area": "work"},
    )
    assert parent.status_code == 200, parent.text

    response = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={
            "name": "Ship launch",
            "category": "career",
            "life_area": "work",
            "parent_goal_id": parent.json()["id"],
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["life_area"] == "work"
    assert data["parent_goal_id"] == parent.json()["id"]


async def test_goal_cannot_parent_itself(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Self parent", "category": "career"},
    )
    goal_id = created.json()["id"]

    response = await client.patch(
        f"/api/goals/{goal_id}",
        headers=auth_headers,
        json={"parent_goal_id": goal_id},
    )
    assert response.status_code == 400


async def test_goal_parent_must_belong_to_current_user(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "goal-owner-1@example.com", "password": "secret", "name": "User 1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "goal-owner-2@example.com", "password": "secret", "name": "User 2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    parent = await client.post(
        "/api/goals",
        headers=h1,
        json={"name": "User 1 goal", "category": "career"},
    )
    assert parent.status_code == 200, parent.text

    response = await client.post(
        "/api/goals",
        headers=h2,
        json={
            "name": "Bad child",
            "category": "career",
            "parent_goal_id": parent.json()["id"],
        },
    )
    assert response.status_code == 400


async def test_list_goals(client, auth_headers):
    await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 2", "category": "career"},
    )
    response = await client.get("/api/goals", headers=auth_headers)
    assert response.status_code == 200
    assert len(response.json()) == 2


async def test_get_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.get(f"/api/goals/{goal_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["name"] == "Goal 1"


async def test_update_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.patch(
        f"/api/goals/{goal_id}",
        headers=auth_headers,
        json={"name": "Updated Goal", "current_value": 10.0},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Goal"
    assert response.json()["current_value"] == 10.0


async def test_delete_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.delete(f"/api/goals/{goal_id}", headers=auth_headers)
    assert response.status_code == 200
    listing = await client.get("/api/goals", headers=auth_headers)
    assert len(listing.json()) == 0


async def test_goals_are_user_scoped(client):
    res1 = await client.post(
        "/api/auth/register",
        json={"email": "user1@example.com", "password": "secret", "name": "User 1"},
    )
    res2 = await client.post(
        "/api/auth/register",
        json={"email": "user2@example.com", "password": "secret", "name": "User 2"},
    )
    h1 = {"Authorization": f"Bearer {res1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {res2.json()['token']}"}

    await client.post("/api/goals", headers=h1, json={"name": "User1 Goal", "category": "fitness"})
    await client.post("/api/goals", headers=h2, json={"name": "User2 Goal", "category": "career"})

    goals1 = await client.get("/api/goals", headers=h1)
    goals2 = await client.get("/api/goals", headers=h2)
    assert len(goals1.json()) == 1
    assert goals1.json()[0]["name"] == "User1 Goal"
    assert len(goals2.json()) == 1
    assert goals2.json()[0]["name"] == "User2 Goal"


# ---- Declared effects ----


async def test_create_goal_declares_goals_effect(client, auth_headers):
    response = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Declared goal", "category": "fitness"},
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("x-data-effects") == "goals"


async def test_update_goal_declares_goals_effect(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.patch(
        f"/api/goals/{goal_id}",
        headers=auth_headers,
        json={"name": "Updated Goal"},
    )
    assert response.status_code == 200, response.text
    assert response.headers.get("x-data-effects") == "goals"


async def test_delete_goal_declares_goals_and_tasks_effects(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.delete(f"/api/goals/{goal_id}", headers=auth_headers)
    assert response.status_code == 200, response.text
    # The delete also detaches the goal's recurring tasks (goal_id -> null),
    # so any task surface holding them has to refetch too.
    assert response.headers.get("x-data-effects") == "goals,tasks"


async def test_goals_list_oldest_first(db, sample_user):
    # The Goals page opens on the first active top-level goal of this order.
    from datetime import datetime

    from app.domains.goals.models import Goal
    from app.domains.goals.service import list_goals

    for name, created in (("Newer", datetime(2026, 3, 1)), ("Older", datetime(2026, 1, 1))):
        db.add(
            Goal(
                user_id=sample_user.id,
                name=name,
                category="mind",
                status="active",
                created_at=created,
            )
        )
    await db.flush()

    assert [goal.name for goal in await list_goals(db, sample_user.id)] == ["Older", "Newer"]
