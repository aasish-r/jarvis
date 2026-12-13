"""#578 backend fixes: note delete cascades, workout kcal guard, meal PATCH effect."""

from datetime import date

import pytest
from sqlalchemy import select

from app.domains.comments.models import CommentAttachment, TaskComment
from app.domains.fitness.models import PhysicalFitnessLog
from app.domains.nutrition.models import NutritionLog

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def auth(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "i578@e.com", "password": "p", "name": "P"},
    )
    body = res.json()
    return {
        "user_id": body["user"]["id"],
        "headers": {"Authorization": f"Bearer {body['token']}"},
    }


async def _note_with_comment(db, user_id, list_id, title):
    from app.domains.notes.models import Note

    note = Note(user_id=user_id, list_id=list_id, title=title, body="", tags=[])
    db.add(note)
    await db.flush()
    comment = TaskComment(user_id=user_id, note_id=note.id, body="c", source="web")
    db.add(comment)
    await db.flush()
    att = CommentAttachment(
        comment_id=comment.id, user_id=user_id, gcs_object="o", mime_type="image/png"
    )
    db.add(att)
    await db.flush()
    return note


async def _counts(db):
    comments = (await db.execute(select(TaskComment))).scalars().all()
    atts = (await db.execute(select(CommentAttachment))).scalars().all()
    return len(comments), len(atts)


async def test_delete_note_keeps_its_comments_for_undo(client, db, auth, fake_gcs):
    """A note delete is soft (#576): comments and attachments stay so Undo restores them.

    #578 fixed orphaned comments by removing them with the note; with soft delete
    nothing is orphaned (the note row remains), and the hard delete of a whole
    list still removes its notes' comments (next test).
    """
    from app.domains.notes.models import NoteList

    lst = NoteList(user_id=auth["user_id"], name="L")
    db.add(lst)
    await db.flush()
    note = await _note_with_comment(db, auth["user_id"], lst.id, "n")
    other = await _note_with_comment(db, auth["user_id"], lst.id, "keep")

    note_id, other_id = note.id, other.id
    res = await client.delete(f"/api/notes/{note_id}", headers=auth["headers"])
    assert res.status_code in (200, 204), res.text

    db.expire_all()
    rows = (await db.execute(select(TaskComment))).scalars().all()
    assert sorted(c.note_id for c in rows) == sorted([note_id, other_id])
    assert len((await db.execute(select(CommentAttachment))).scalars().all()) == 2

    restored = await client.post(f"/api/notes/{note_id}/restore", headers=auth["headers"])
    assert restored.status_code == 200, restored.text
    assert restored.json()["comment_count"] == 1


async def test_delete_note_list_removes_comments_of_all_its_notes(client, db, auth, fake_gcs):
    from app.domains.notes.models import NoteList

    lst = NoteList(user_id=auth["user_id"], name="L")
    db.add(lst)
    await db.flush()
    await _note_with_comment(db, auth["user_id"], lst.id, "a")
    await _note_with_comment(db, auth["user_id"], lst.id, "b")

    list_id = lst.id
    res = await client.delete(f"/api/notes/lists/{list_id}", headers=auth["headers"])
    assert res.status_code in (200, 204), res.text

    db.expire_all()
    assert await _counts(db) == (0, 0)


async def _workout(db, user_id, source):
    log = PhysicalFitnessLog(
        user_id=user_id,
        date=date.today(),
        log_type="workout",
        exercise_name="Running",
        duration_minutes=30,
        calories_burned=777.0,
        calorie_source=source,
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    return log


@pytest.mark.parametrize("source", ["user", "user_declared"])
async def test_patch_duration_keeps_owner_typed_calories(client, db, auth, source):
    log = await _workout(db, auth["user_id"], source)
    res = await client.patch(
        f"/api/fitness/logs/{log.id}", headers=auth["headers"], json={"duration_minutes": 60}
    )
    assert res.status_code == 200, res.text
    assert res.json()["calories_burned"] == 777.0
    assert res.json()["duration_minutes"] == 60


async def test_patch_with_new_calories_applies_them(client, db, auth):
    log = await _workout(db, auth["user_id"], "user_declared")
    res = await client.patch(
        f"/api/fitness/logs/{log.id}",
        headers=auth["headers"],
        json={"duration_minutes": 60, "calories_burned": 123.0},
    )
    assert res.json()["calories_burned"] == 123.0


async def test_patch_duration_still_recomputes_estimated_calories(client, db, auth):
    log = await _workout(db, auth["user_id"], "met_default")
    res = await client.patch(
        f"/api/fitness/logs/{log.id}", headers=auth["headers"], json={"duration_minutes": 60}
    )
    assert res.json()["calories_burned"] != 777.0


async def test_patch_meal_declares_fitness_effect(client, db, auth):
    log = NutritionLog(
        user_id=auth["user_id"],
        date=date.today(),
        meal_type="lunch",
        description="Salad",
        status="confirmed",
    )
    db.add(log)
    await db.flush()
    res = await client.patch(
        f"/api/fitness/meals/{log.id}", headers=auth["headers"], json={"meal_name": "Bowl"}
    )
    assert res.status_code == 200, res.text
    assert "fitness" in res.headers.get("x-data-effects", "").split(",")
