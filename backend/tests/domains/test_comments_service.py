import pytest


@pytest.fixture
async def sample_task(db, sample_user):
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning")
    db.add(t)
    await db.flush()
    return t


@pytest.mark.asyncio
async def test_create_comment_text_only(db, sample_user, sample_task):
    from app.domains.comments.service import create_comment

    c = await create_comment(
        db,
        sample_user.id,
        sample_task.id,
        body="hello",
        source="web",
        attachment_ids=[],
    )
    assert c.body == "hello"
    assert c.source == "web"
    assert c.task_id == sample_task.id


@pytest.mark.asyncio
async def test_create_comment_image_only(db, sample_user, sample_task, fake_gcs):
    from app.domains.comments.service import create_comment, register_attachment_for_upload

    a = await register_attachment_for_upload(
        db,
        sample_user.id,
        filename="x.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    c = await create_comment(
        db,
        sample_user.id,
        sample_task.id,
        body=None,
        source="web",
        attachment_ids=[a.id],
    )
    assert c.body is None
    await db.refresh(a)
    assert a.comment_id == c.id


@pytest.mark.asyncio
async def test_list_comments_chronological(db, sample_user, sample_task):
    from app.domains.comments.service import create_comment, list_comments_for_task

    a = await create_comment(
        db, sample_user.id, sample_task.id, body="first", source="web", attachment_ids=[]
    )
    b = await create_comment(
        db, sample_user.id, sample_task.id, body="second", source="web", attachment_ids=[]
    )
    rows = await list_comments_for_task(db, sample_user.id, sample_task.id)
    assert [c.id for c in rows] == [a.id, b.id]


@pytest.mark.asyncio
async def test_cross_user_returns_404(db, sample_user, sample_task):
    from app.core.models import User
    from app.domains.comments.service import list_comments_for_task

    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()

    with pytest.raises(LookupError):
        await list_comments_for_task(db, other.id, sample_task.id)


@pytest.mark.asyncio
async def test_delete_comment_cascades_and_queues_gcs_deletes(
    db, sample_user, sample_task, fake_gcs
):
    from app.domains.comments.service import (
        create_comment,
        delete_comment,
        register_attachment_for_upload,
    )

    a = await register_attachment_for_upload(
        db,
        sample_user.id,
        filename="x.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    c = await create_comment(
        db,
        sample_user.id,
        sample_task.id,
        body=None,
        source="web",
        attachment_ids=[a.id],
    )
    gcs_obj = a.gcs_object
    await delete_comment(db, sample_user.id, c.id)
    assert gcs_obj in fake_gcs.deleted
