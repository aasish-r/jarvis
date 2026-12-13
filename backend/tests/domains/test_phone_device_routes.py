"""The phone acts on tasks and focus sessions with its paired device token."""

import pytest

from app.core.auth.service import create_token
from app.domains.tasks.models import Task


def _jwt(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


@pytest.fixture
async def device(client, sample_user):
    code = (await client.post("/api/wellbeing/link", headers=_jwt(sample_user.id))).json()["code"]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    return {"Authorization": f"Bearer {exchange.json()['token']}"}


async def _task(db, user, **fields) -> str:
    task = Task(user_id=user.id, title="Phone task", status="confirmed", **fields)
    db.add(task)
    await db.commit()
    return task.id


async def test_complete_skip_defer_accept_a_device_token(client, db, sample_user, device):
    done = await _task(db, sample_user)
    skipped = await _task(db, sample_user)
    deferred = await _task(db, sample_user)

    r = await client.post(f"/api/tasks/{done}/complete", headers=device)
    assert r.status_code == 200 and r.json()["status"] == "done"
    r = await client.post(f"/api/tasks/{skipped}/skip", headers=device)
    assert r.status_code == 200 and r.json()["status"] == "skipped"
    r = await client.post(f"/api/tasks/{deferred}/defer", headers=device)
    assert r.status_code == 200


async def test_delete_then_restore_with_a_device_token(client, db, sample_user, device):
    task_id = await _task(db, sample_user)

    assert (await client.delete(f"/api/tasks/{task_id}", headers=device)).status_code == 200
    assert (await client.get(f"/api/tasks/{task_id}", headers=device)).status_code in (401, 403)
    assert (
        await client.get(f"/api/tasks/{task_id}", headers=_jwt(sample_user.id))
    ).status_code == 404

    restored = await client.post(f"/api/tasks/{task_id}/restore", headers=device)
    assert restored.status_code == 200
    assert restored.json()["id"] == task_id
    assert (
        await client.get(f"/api/tasks/{task_id}", headers=_jwt(sample_user.id))
    ).status_code == 200


async def test_restore_a_skipped_task_reopens_it(client, db, sample_user, device):
    task_id = await _task(db, sample_user)
    await client.post(f"/api/tasks/{task_id}/skip", headers=device)

    restored = await client.post(f"/api/tasks/{task_id}/restore", headers=device)

    assert restored.status_code == 200
    assert restored.json()["status"] == "confirmed"


async def test_restore_an_open_task_is_a_conflict(client, db, sample_user, device):
    task_id = await _task(db, sample_user)

    assert (await client.post(f"/api/tasks/{task_id}/restore", headers=device)).status_code == 409
    assert (
        await client.post("/api/tasks/nope/restore", headers=_jwt(sample_user.id))
    ).status_code == 404


async def test_finish_focus_session_accepts_a_device_token(client, sample_user, device):
    started = await client.post("/api/planner/focus-sessions/start", headers=_jwt(sample_user.id))
    slot_id = started.json()["id"]

    finished = await client.post(f"/api/planner/focus-sessions/{slot_id}/finish", headers=device)

    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] != "in_progress"


async def test_device_tasks_rows_carry_id_title_status(client, db, sample_user, device):
    await _task(db, sample_user)

    rows = (await client.get("/api/planner/device/tasks", headers=device)).json()["tasks"]

    assert {"id", "title", "status", "due_date", "scheduled_date"} <= set(rows[0])
