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
