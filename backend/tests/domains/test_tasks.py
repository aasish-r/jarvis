import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_task(client, auth_headers):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Write code"})
    assert res.status_code == 200
    assert res.json()["title"] == "Write code"
    assert res.json()["priority"] == 3
    # User-created tasks land in "confirmed" (backlog), not "pending_review"
    assert res.json()["status"] == "confirmed"


async def test_create_task_with_schedule_gets_scheduled_status(client, auth_headers):
    res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Timed task", "scheduled_date": "2026-05-03"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"


async def test_list_tasks(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T2", "priority": 1})
    res = await client.get("/api/tasks", headers=auth_headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_get_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.get(f"/api/tasks/{tid}", headers=auth_headers)
    assert res.status_code == 200


async def test_update_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.patch(
        f"/api/tasks/{tid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed"


async def test_delete_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.delete(f"/api/tasks/{tid}", headers=auth_headers)
    assert res.status_code == 200


async def test_filter_by_status(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    t2 = await client.post("/api/tasks", headers=auth_headers, json={"title": "T2"})
    await client.patch(
        f"/api/tasks/{t2.json()['id']}", headers=auth_headers, json={"status": "scheduled"}
    )
    res = await client.get("/api/tasks?status=confirmed", headers=auth_headers)
    assert len(res.json()) == 1


async def test_filter_by_priority(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1", "priority": 1})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T2", "priority": 5})
    res = await client.get("/api/tasks?priority=1", headers=auth_headers)
    assert len(res.json()) == 1
    assert res.json()[0]["priority"] == 1


async def test_tasks_are_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post("/api/tasks", headers=h1, json={"title": "U1 task"})
    await client.post("/api/tasks", headers=h2, json={"title": "U2 task"})
    t1 = await client.get("/api/tasks", headers=h1)
    t2 = await client.get("/api/tasks", headers=h2)
    assert len(t1.json()) == 1 and t1.json()[0]["title"] == "U1 task"
    assert len(t2.json()) == 1 and t2.json()[0]["title"] == "U2 task"


async def test_patch_status_to_done_sets_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Ship it", "scheduled_date": "2026-05-03"},
    )
    tid = created.json()["id"]
    assert created.json()["completed_at"] is None

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    assert res.status_code == 200
    assert res.json()["status"] == "done"
    assert res.json()["completed_at"] is not None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.status_code == 200
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("scheduled", "done") in transitions


async def test_patch_status_out_of_done_clears_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Undo me", "scheduled_date": "2026-05-03"},
    )
    tid = created.json()["id"]

    await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    res = await client.patch(
        f"/api/tasks/{tid}", headers=auth_headers, json={"status": "scheduled"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["completed_at"] is None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("done", "scheduled") in transitions


async def test_patch_without_status_change_does_not_log_event(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old title"})
    tid = created.json()["id"]

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"title": "New title"})
    assert res.status_code == 200
    assert res.json()["title"] == "New title"

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.json() == []
