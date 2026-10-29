import pytest


@pytest.mark.asyncio
async def test_note_response_includes_comment_count(client, db, fake_gcs):
    from app.core.auth.service import hash_password
    from app.core.models import User
    from app.domains.notes.models import Note, NoteList

    u = User(email="ncc@e.com", password_hash=hash_password("p"), name="NCC")
    db.add(u)
    await db.flush()
    note_list = NoteList(user_id=u.id, name="Ideas")
    db.add(note_list)
    await db.flush()
    commented = Note(user_id=u.id, list_id=note_list.id, title="Ramen", body="", tags=[])
    plain = Note(user_id=u.id, list_id=note_list.id, title="Pho", body="", tags=[])
    db.add_all([commented, plain])
    await db.flush()

    login = await client.post("/api/auth/login", json={"email": "ncc@e.com", "password": "p"})
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    r0 = await client.get("/api/notes", headers=headers)
    assert r0.status_code == 200
    assert {n["id"]: n["comment_count"] for n in r0.json()} == {
        commented.id: 0,
        plain.id: 0,
    }

    await client.post(
        f"/api/comments/notes/{commented.id}/comments",
        headers=headers,
        json={"body": "try Ichiran", "attachment_ids": []},
    )

    # The list read counts in one batched query: one note has a comment, the other does not.
    r1 = await client.get("/api/notes", headers=headers)
    counts = {n["id"]: n["comment_count"] for n in r1.json()}
    assert counts[commented.id] == 1
    assert counts[plain.id] == 0

    # A single-list read and a single-note (PATCH) read carry the same count.
    by_list = await client.get(f"/api/notes?list_id={note_list.id}", headers=headers)
    assert {n["id"]: n["comment_count"] for n in by_list.json()}[commented.id] == 1

    patched = await client.patch(
        f"/api/notes/{commented.id}", headers=headers, json={"is_favourite": True}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["comment_count"] == 1


@pytest.mark.asyncio
async def test_service_reads_attach_comment_count_to_note_rows(db, sample_user):
    """Capabilities read Note rows directly, so the count must ride the row."""
    from app.domains.comments.service import create_comment
    from app.domains.notes import service as notes_service

    note_list = await notes_service.create_note_list(db, sample_user.id, "Ideas")
    commented = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Ramen"}
    )
    plain = await notes_service.create_note(
        db, sample_user.id, {"list_id": note_list.id, "title": "Pho"}
    )

    assert (await notes_service.get_note(db, sample_user.id, commented.id)).comment_count == 0

    await create_comment(
        db, sample_user.id, body="try Ichiran", attachment_ids=[], note_id=commented.id
    )

    rows = await notes_service.list_notes(db, sample_user.id)
    assert {note.title: note.comment_count for note in rows} == {"Ramen": 1, "Pho": 0}
    assert (await notes_service.get_note(db, sample_user.id, plain.id)).comment_count == 0
    assert (await notes_service.get_note(db, sample_user.id, commented.id)).comment_count == 1
