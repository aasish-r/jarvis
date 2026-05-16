import pytest


@pytest.mark.asyncio
async def test_reply_with_keyword_done_marks_complete(db, sample_user, fake_gcs):
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_reply import handle_reply

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t)
    await db.flush()

    actions = await handle_reply(
        db,
        user_id=sample_user.id,
        task=t,
        text="done",
        photo_attachment_ids=[],
        source_message_id="42",
        llm=None,
    )
    assert any(a["action"] == "complete" for a in actions)
    await db.refresh(t)
    assert t.status == "done"


@pytest.mark.asyncio
async def test_reply_with_photo_only_creates_comment(db, sample_user, fake_gcs):
    from app.domains.comments.service import create_telegram_attachment
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_reply import handle_reply

    t = Task(user_id=sample_user.id, title="x", status="confirmed")
    db.add(t)
    await db.flush()

    a = await create_telegram_attachment(
        db,
        sample_user.id,
        gcs_object="users/x/comments/y/z.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )

    actions = await handle_reply(
        db,
        user_id=sample_user.id,
        task=t,
        text="",
        photo_attachment_ids=[a.id],
        source_message_id="42",
        llm=None,
    )
    assert [act["action"] for act in actions] == ["comment"]
    await db.refresh(a)
    assert a.comment_id is not None
