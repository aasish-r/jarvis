import pytest

from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.events_service import get_deferral_stats, list_events_for_task, log_event
from app.domains.tasks.models import Task


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "events@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_task(auth_and_user, db):
    _, user_id = auth_and_user
    task = Task(user_id=user_id, title="Test task", status="confirmed")
    db.add(task)
    await db.flush()
    return task


async def test_log_event_creates_record(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    event = await log_event(
        db, seed_task.id, user_id, "confirmed", "scheduled", reason=None, metadata=None
    )
    assert event.task_id == seed_task.id
    assert event.from_status == "confirmed"
    assert event.to_status == "scheduled"


async def test_log_event_with_reason_and_metadata(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    event = await log_event(
        db,
        seed_task.id,
        user_id,
        "scheduled",
        "confirmed",
        reason="Too busy today",
        metadata={"original_date": "2026-05-06"},
    )
    assert event.reason == "Too busy today"
    assert event.metadata_json == {"original_date": "2026-05-06"}


async def test_list_events_for_task(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    await log_event(db, seed_task.id, user_id, "confirmed", "scheduled")
    await log_event(db, seed_task.id, user_id, "scheduled", "in_progress")
    events = await list_events_for_task(db, seed_task.id)
    assert len(events) == 2
    assert events[0].to_status == "scheduled"
    assert events[1].to_status == "in_progress"


async def test_get_deferral_stats(db, auth_and_user):
    _, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="Task A", status="confirmed", deferred_count=3)
    t2 = Task(user_id=user_id, title="Task B", status="confirmed", deferred_count=1)
    t3 = Task(user_id=user_id, title="Task C", status="done", deferred_count=0)
    db.add_all([t1, t2, t3])
    await db.flush()
    for i in range(3):
        await log_event(db, t1.id, user_id, "scheduled", "confirmed", reason=f"Reason {i}")
    await log_event(db, t2.id, user_id, "scheduled", "confirmed", reason="Busy")

    stats = await get_deferral_stats(db, user_id)
    assert stats["total_deferrals"] == 4
    assert stats["most_deferred_task"]["title"] == "Task A"
    assert stats["most_deferred_task"]["count"] == 3
