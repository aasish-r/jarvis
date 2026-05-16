import pytest


@pytest.mark.asyncio
async def test_task_response_includes_comment_count(client, db, fake_gcs):
    from app.core.auth.service import hash_password
    from app.core.models import User
    from app.domains.tasks.models import Task

    u = User(email="cc@e.com", password_hash=hash_password("p"), name="CC")
    db.add(u)
    await db.flush()
    t = Task(user_id=u.id, title="t1")
    db.add(t)
    await db.flush()

    r = await client.post("/api/auth/login", json={"email": "cc@e.com", "password": "p"})
    headers = {"Authorization": f"Bearer {r.json()['token']}"}

    r0 = await client.get("/api/tasks", headers=headers)
    assert r0.status_code == 200
    assert r0.json()[0]["comment_count"] == 0

    await client.post(
        f"/api/tasks/{t.id}/comments",
        headers=headers,
        json={"body": "hi", "attachment_ids": []},
    )
    r1 = await client.get("/api/tasks", headers=headers)
    assert r1.json()[0]["comment_count"] == 1
