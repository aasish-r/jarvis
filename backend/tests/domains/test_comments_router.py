import pytest


async def _login(client, db):
    """Helper: return Authorization header for sample_user using existing /api/auth/login."""
    from app.core.auth.service import hash_password
    from app.core.models import User

    pw_hash = hash_password("pass123")
    u = User(email="rt@e.com", password_hash=pw_hash, name="RT")
    db.add(u)
    await db.flush()
    r = await client.post(
        "/api/auth/login",
        json={"email": "rt@e.com", "password": "pass123"},  # pragma: allowlist secret
    )
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}, u


@pytest.mark.asyncio
async def test_create_and_list_comment(client, db, fake_gcs):
    headers, user = await _login(client, db)
    from app.domains.tasks.models import Task

    t = Task(user_id=user.id, title="t1")
    db.add(t)
    await db.flush()

    r = await client.post(
        f"/api/tasks/{t.id}/comments",
        headers=headers,
        json={"body": "hello", "attachment_ids": []},
    )
    assert r.status_code == 200, r.text
    cid = r.json()["id"]

    r2 = await client.get(f"/api/tasks/{t.id}/comments", headers=headers)
    assert r2.status_code == 200
    assert [c["id"] for c in r2.json()] == [cid]


@pytest.mark.asyncio
async def test_sign_upload_returns_signed_url(client, db, fake_gcs):
    headers, user = await _login(client, db)
    r = await client.post(
        "/api/comments/attachments/sign-upload",
        headers=headers,
        json={"filename": "x.jpg", "mime_type": "image/jpeg", "size_bytes": 100},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["upload_url"].startswith("https://fake.gcs/upload/")
    assert body["attachment_id"]
    assert body["gcs_object"]
