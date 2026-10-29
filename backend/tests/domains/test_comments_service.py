import pytest


@pytest.fixture
async def sample_task(db, sample_user):
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning")
    db.add(t)
    await db.flush()
    return t


@pytest.fixture
async def sample_note(db, sample_user):
    from app.domains.notes.service import create_note, create_note_list

    note_list = await create_note_list(db, sample_user.id, "Ideas")
    return await create_note(
        db,
        sample_user.id,
        {"list_id": note_list.id, "title": "Ramen places"},
    )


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
async def test_create_detached_attachment_uses_explicit_id(db, sample_user):
    """Telegram ingest passes a pre-generated id so the GCS path matches the row."""
    import uuid

    from app.domains.comments.service import create_detached_attachment

    explicit_id = str(uuid.uuid4())
    a = await create_detached_attachment(
        db,
        sample_user.id,
        id=explicit_id,
        gcs_object=f"users/{sample_user.id}/comments/{explicit_id}/x.jpg",
        mime_type="image/jpeg",
        size_bytes=4242,
    )
    assert a.id == explicit_id
    assert a.comment_id is None
    assert a.uploaded is True
    assert a.gcs_object.endswith("/x.jpg")
    assert a.mime_type == "image/jpeg"
    assert a.size_bytes == 4242


@pytest.mark.asyncio
async def test_create_comment_cannot_claim_health_owned_attachment(db, sample_user, sample_task):
    from datetime import date

    from app.domains.comments.service import create_comment, create_detached_attachment
    from app.domains.health.attachments import claim_attachments
    from app.domains.health.models import HealthIssue, HealthOccurrence

    issue = HealthIssue(
        user_id=sample_user.id,
        domain="physical",
        display_name="Headache",
        normalized_name="headache",
        primary_category="Neurological",
    )
    db.add(issue)
    await db.flush()
    occurrence = HealthOccurrence(
        user_id=sample_user.id,
        issue_id=issue.id,
        start_date=date(2026, 7, 25),
        source_type="direct",
    )
    db.add(occurrence)
    await db.flush()
    attachment = await create_detached_attachment(
        db,
        sample_user.id,
        gcs_object=f"users/{sample_user.id}/comments/image.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    await claim_attachments(db, sample_user.id, occurrence.id, [attachment.id])

    with pytest.raises(LookupError):
        await create_comment(
            db,
            sample_user.id,
            sample_task.id,
            body=None,
            source="web",
            attachment_ids=[attachment.id],
        )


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


@pytest.mark.asyncio
async def test_create_and_list_note_comments(db, sample_user, sample_note):
    from app.domains.comments.service import create_comment, list_comments

    first = await create_comment(
        db, sample_user.id, body="try Ichiran", attachment_ids=[], note_id=sample_note.id
    )
    second = await create_comment(
        db, sample_user.id, body="also try Ippudo", attachment_ids=[], note_id=sample_note.id
    )

    assert first.task_id is None
    assert first.note_id == sample_note.id
    rows = await list_comments(db, sample_user.id, note_id=sample_note.id)
    assert [c.id for c in rows] == [first.id, second.id]


@pytest.mark.asyncio
async def test_note_comment_claims_attachments(db, sample_user, sample_note, fake_gcs):
    from app.domains.comments.service import (
        create_comment,
        register_attachment_for_upload,
    )

    a = await register_attachment_for_upload(
        db,
        sample_user.id,
        filename="ramen.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    c = await create_comment(
        db, sample_user.id, body=None, attachment_ids=[a.id], note_id=sample_note.id
    )

    await db.refresh(a)
    assert a.comment_id == c.id


@pytest.mark.asyncio
async def test_note_comments_are_owner_scoped(db, sample_user, sample_note):
    from app.core.models import User
    from app.domains.comments.service import create_comment, list_comments

    other = User(email="other-commenter@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()

    with pytest.raises(LookupError):
        await list_comments(db, other.id, note_id=sample_note.id)
    with pytest.raises(LookupError):
        await create_comment(
            db, other.id, body="not mine", attachment_ids=[], note_id=sample_note.id
        )


@pytest.mark.asyncio
async def test_comment_requires_exactly_one_parent(db, sample_user, sample_task, sample_note):
    from app.domains.comments.service import create_comment, list_comments

    with pytest.raises(ValueError):
        await create_comment(db, sample_user.id, body="orphan", attachment_ids=[])
    with pytest.raises(ValueError):
        await create_comment(
            db,
            sample_user.id,
            body="two parents",
            attachment_ids=[],
            task_id=sample_task.id,
            note_id=sample_note.id,
        )
    with pytest.raises(ValueError):
        await list_comments(db, sample_user.id)
    with pytest.raises(ValueError):
        await list_comments(db, sample_user.id, task_id=sample_task.id, note_id=sample_note.id)


@pytest.mark.asyncio
async def test_positional_task_parent_stays_supported_for_the_materializer(
    db, sample_user, sample_task
):
    """The task action materializer predates the parent split and passes task_id positionally."""
    from app.domains.comments.service import create_comment

    c = await create_comment(
        db, sample_user.id, sample_task.id, body="legacy", source="ai", attachment_ids=[]
    )

    assert c.task_id == sample_task.id
    assert c.note_id is None
    assert c.source == "ai"
