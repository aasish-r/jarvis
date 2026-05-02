from datetime import date

import pytest

from app.domains.tasks.models import Task


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "lifecycle@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_backlog_task(auth_and_user, db):
    _, user_id = auth_and_user
    task = Task(
        user_id=user_id,
        title="Backlog task",
        status="confirmed",
        priority=3,
        estimated_minutes=30,
        effort_level="medium",
        effort_category="admin",
    )
    db.add(task)
    await db.flush()
    return task


async def test_schedule_task(client, auth_and_user, seed_backlog_task):
    headers, _ = auth_and_user
    res = await client.patch(
        f"/api/tasks/{seed_backlog_task.id}/schedule",
        headers=headers,
        json={"scheduled_date": "2026-05-06", "scheduled_time": "14:00"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["scheduled_date"] == "2026-05-06"
    assert res.json()["scheduled_time"] == "14:00:00"


async def test_start_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id, title="Scheduled task", status="scheduled", scheduled_date=date(2026, 5, 6)
    )
    db.add(task)
    await db.flush()

    res = await client.post(f"/api/tasks/{task.id}/start", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "in_progress"


async def test_complete_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="In progress task", status="in_progress")
    db.add(task)
    await db.flush()

    res = await client.post(f"/api/tasks/{task.id}/complete", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "done"
    assert res.json()["completed_at"] is not None


async def test_skip_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="Skip me", status="scheduled")
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/skip", headers=headers, json={"reason": "Not relevant anymore"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "skipped"


async def test_defer_task_with_new_date(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id, title="Defer me", status="scheduled", scheduled_date=date(2026, 5, 6)
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer",
        headers=headers,
        json={"new_date": "2026-05-08", "reason": "Too busy today"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["scheduled_date"] == "2026-05-08"
    assert res.json()["deferred_count"] == 1


async def test_defer_task_without_date_goes_to_backlog(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id,
        title="Defer to backlog",
        status="scheduled",
        scheduled_date=date(2026, 5, 6),
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer", headers=headers, json={"reason": "Maybe next week"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed"
    assert res.json()["scheduled_date"] is None
    assert res.json()["deferred_count"] == 1


async def test_defer_increments_count(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id,
        title="Defer twice",
        status="scheduled",
        scheduled_date=date(2026, 5, 6),
        deferred_count=2,
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer", headers=headers, json={"reason": "Again"}
    )
    assert res.json()["deferred_count"] == 3


async def test_list_week_tasks(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(
        user_id=user_id, title="Monday task", status="scheduled", scheduled_date=date(2026, 5, 4)
    )
    t2 = Task(
        user_id=user_id, title="Wednesday task", status="scheduled", scheduled_date=date(2026, 5, 6)
    )
    t3 = Task(
        user_id=user_id,
        title="Next week task",
        status="scheduled",
        scheduled_date=date(2026, 5, 12),
    )
    db.add_all([t1, t2, t3])
    await db.flush()

    res = await client.get("/api/tasks/week?date=2026-05-04", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    titles = [t["title"] for t in data]
    assert "Monday task" in titles
    assert "Wednesday task" in titles
    assert "Next week task" not in titles


async def test_list_backlog(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="Backlog item", status="confirmed")
    t2 = Task(user_id=user_id, title="Overdue", status="scheduled", scheduled_date=date(2020, 1, 1))
    t3 = Task(
        user_id=user_id,
        title="Scheduled future",
        status="scheduled",
        scheduled_date=date(2030, 1, 1),
    )
    t4 = Task(user_id=user_id, title="Done task", status="done")
    db.add_all([t1, t2, t3, t4])
    await db.flush()

    res = await client.get("/api/tasks/backlog", headers=headers)
    assert res.status_code == 200
    titles = [t["title"] for t in res.json()]
    assert "Backlog item" in titles
    assert "Overdue" in titles
    assert "Scheduled future" not in titles
    assert "Done task" not in titles


async def test_task_events_logged_on_complete(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="Complete me", status="in_progress")
    db.add(task)
    await db.flush()

    await client.post(f"/api/tasks/{task.id}/complete", headers=headers)
    events_res = await client.get(f"/api/tasks/{task.id}/events", headers=headers)
    assert events_res.status_code == 200
    events = events_res.json()
    assert len(events) == 1
    assert events[0]["from_status"] == "in_progress"
    assert events[0]["to_status"] == "done"
