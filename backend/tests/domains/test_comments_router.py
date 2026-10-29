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


async def _create_note(client, headers, title="Ramen places"):
    list_response = await client.post("/api/notes/lists", headers=headers, json={"name": "Ideas"})
    list_id = list_response.json()["id"]
    note_response = await client.post(
        "/api/notes", headers=headers, json={"list_id": list_id, "title": title}
    )
    return note_response.json()["id"]


@pytest.mark.asyncio
async def test_create_and_list_note_comment(client, db, fake_gcs):
    headers, _ = await _login(client, db)
    note_id = await _create_note(client, headers)

    created = await client.post(
        f"/api/comments/notes/{note_id}/comments",
        headers=headers,
        json={"body": "try Ichiran", "attachment_ids": []},
    )

    assert created.status_code == 200, created.text
    body = created.json()
    assert body["note_id"] == note_id
    assert body["task_id"] is None
    assert body["source"] == "web"

    listed = await client.get(f"/api/comments/notes/{note_id}/comments", headers=headers)
    assert listed.status_code == 200
    assert [c["id"] for c in listed.json()] == [body["id"]]


@pytest.mark.asyncio
async def test_note_comment_routes_404_for_another_users_note(client, db, fake_gcs):
    headers, _ = await _login(client, db)
    from app.core.models import User
    from app.domains.notes.models import Note, NoteList

    other = User(email="note-owner@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    other_list = NoteList(user_id=other.id, name="Their list")
    db.add(other_list)
    await db.flush()
    other_note = Note(user_id=other.id, list_id=other_list.id, title="Their note", body="", tags=[])
    db.add(other_note)
    await db.flush()

    listed = await client.get(f"/api/comments/notes/{other_note.id}/comments", headers=headers)
    created = await client.post(
        f"/api/comments/notes/{other_note.id}/comments",
        headers=headers,
        json={"body": "sneaky", "attachment_ids": []},
    )

    assert listed.status_code == 404
    assert created.status_code == 404


@pytest.mark.asyncio
async def test_note_comment_requires_body_or_attachment(client, db, fake_gcs):
    headers, _ = await _login(client, db)
    note_id = await _create_note(client, headers)

    response = await client.post(
        f"/api/comments/notes/{note_id}/comments",
        headers=headers,
        json={"body": None, "attachment_ids": []},
    )

    assert response.status_code == 400
