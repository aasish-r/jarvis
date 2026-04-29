import pytest

from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.tasks.models import Task


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_pending_empty(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.get("/api/review/pending", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["tasks"] == []
    assert data["fitness"] == []


async def test_pending_aggregates_across_domains(client, auth_and_user, db):
    from datetime import date

    headers, user_id = auth_and_user
    db.add(Task(user_id=user_id, title="T1", status="pending_review"))
    db.add(Task(user_id=user_id, title="T2", status="confirmed"))
    db.add(
        PhysicalFitnessLog(
            user_id=user_id, date=date(2026, 4, 29), log_type="workout", status="pending_review"
        )
    )
    await db.flush()
    res = await client.get("/api/review/pending", headers=headers)
    data = res.json()
    assert len(data["tasks"]) == 1
    assert len(data["fitness"]) == 1


async def test_bulk_confirm(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="T1", status="pending_review")
    db.add(t1)
    await db.flush()
    res = await client.patch(
        "/api/review/bulk",
        headers=headers,
        json={"actions": [{"table": "tasks", "id": t1.id, "action": "confirm"}]},
    )
    assert res.status_code == 200
    assert res.json()["processed"] == 1
    # verify status changed
    pending = await client.get("/api/review/pending", headers=headers)
    assert len(pending.json()["tasks"]) == 0


async def test_bulk_reject(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="T1", status="pending_review")
    db.add(t1)
    await db.flush()
    res = await client.patch(
        "/api/review/bulk",
        headers=headers,
        json={"actions": [{"table": "tasks", "id": t1.id, "action": "reject"}]},
    )
    assert res.json()["processed"] == 1


async def test_bulk_edit(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="T1", status="pending_review")
    db.add(t1)
    await db.flush()
    res = await client.patch(
        "/api/review/bulk",
        headers=headers,
        json={
            "actions": [
                {
                    "table": "tasks",
                    "id": t1.id,
                    "action": "edit",
                    "edits": {"title": "Updated Title"},
                }
            ]
        },
    )
    assert res.status_code == 200
    assert res.json()["processed"] == 1
    # verify task was updated and confirmed
    pending = await client.get("/api/review/pending", headers=headers)
    assert len(pending.json()["tasks"]) == 0


async def test_review_user_scoped(client, db):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    u1_id = r1.json()["user"]["id"]
    db.add(Task(user_id=u1_id, title="U1 task", status="pending_review"))
    await db.flush()
    pending1 = await client.get("/api/review/pending", headers=h1)
    pending2 = await client.get("/api/review/pending", headers=h2)
    assert len(pending1.json()["tasks"]) == 1
    assert len(pending2.json()["tasks"]) == 0
