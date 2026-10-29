import pytest


@pytest.mark.asyncio
async def test_task_comment_columns_exist(db, sample_user):
    from app.domains.comments.models import TaskComment

    c = TaskComment(
        user_id=sample_user.id,
        task_id="dummy-task",
        body="hello",
        source="web",
    )
    db.add(c)
    await db.flush()
    assert c.id
    assert c.created_at
    assert c.updated_at
    assert c.source == "web"


@pytest.mark.asyncio
async def test_comment_attachment_columns_exist(db, sample_user):
    from app.domains.comments.models import CommentAttachment

    a = CommentAttachment(
        user_id=sample_user.id,
        gcs_object="users/u1/comments/a1/x.jpg",
        mime_type="image/jpeg",
        uploaded=False,
    )
    db.add(a)
    await db.flush()
    assert a.id
    assert a.uploaded is False


@pytest.mark.asyncio
async def test_task_comment_can_attach_to_a_note(db, sample_user):
    from app.domains.comments.models import TaskComment
    from app.domains.notes.models import Note, NoteList

    note_list = NoteList(user_id=sample_user.id, name="Ideas")
    db.add(note_list)
    await db.flush()
    note = Note(user_id=sample_user.id, list_id=note_list.id, title="Ramen", body="", tags=[])
    db.add(note)
    await db.flush()

    comment = TaskComment(user_id=sample_user.id, note_id=note.id, body="hello", source="web")
    db.add(comment)
    await db.flush()

    assert comment.task_id is None
    assert comment.note_id == note.id


@pytest.mark.asyncio
async def test_comment_requires_a_parent(db, sample_user):
    from sqlalchemy.exc import IntegrityError

    from app.domains.comments.models import TaskComment

    db.add(TaskComment(user_id=sample_user.id, body="orphan", source="web"))

    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


@pytest.mark.asyncio
async def test_comment_rejects_two_parents(db, sample_user):
    from sqlalchemy.exc import IntegrityError

    from app.domains.comments.models import TaskComment

    db.add(
        TaskComment(
            user_id=sample_user.id,
            task_id="some-task",
            note_id="some-note",
            body="two parents",
            source="web",
        )
    )

    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()
