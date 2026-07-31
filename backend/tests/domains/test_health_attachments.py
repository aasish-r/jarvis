import logging
from contextlib import asynccontextmanager
from datetime import date

import pytest
from sqlalchemy import select


async def _occurrence(db, user_id: str):
    from app.domains.health.models import HealthIssue, HealthOccurrence

    issue = HealthIssue(
        user_id=user_id,
        domain="physical",
        display_name="Headache",
        normalized_name="headache",
        primary_category="Neurological",
    )
    db.add(issue)
    await db.flush()
    occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=issue.id,
        start_date=date(2026, 7, 25),
        source_type="direct",
    )
    db.add(occurrence)
    await db.flush()
    return occurrence


async def _uploaded_attachment(db, user_id: str):
    from app.domains.comments.service import create_telegram_attachment

    return await create_telegram_attachment(
        db,
        user_id,
        gcs_object=f"users/{user_id}/comments/image.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )


@pytest.mark.asyncio
async def test_claim_requires_uploaded_detached_attachment_owned_by_user(db, sample_user):
    from app.core.models import User
    from app.domains.comments.service import (
        create_telegram_attachment,
        register_attachment_for_upload,
    )
    from app.domains.health.attachments import claim_attachments

    occurrence = await _occurrence(db, sample_user.id)
    pending = await register_attachment_for_upload(
        db, sample_user.id, filename="x.jpg", mime_type="image/jpeg", size_bytes=100
    )

    with pytest.raises(LookupError):
        await claim_attachments(db, sample_user.id, occurrence.id, [pending.id])

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await create_telegram_attachment(
        db,
        other.id,
        gcs_object=f"users/{other.id}/comments/image.jpg",
        mime_type="image/jpeg",
        size_bytes=100,
    )
    with pytest.raises(LookupError):
        await claim_attachments(db, sample_user.id, occurrence.id, [foreign.id])


@pytest.mark.asyncio
async def test_claim_creates_one_exclusive_occurrence_link(db, sample_user):
    from app.domains.health.attachments import claim_attachments

    attachment = await _uploaded_attachment(db, sample_user.id)
    first = await _occurrence(db, sample_user.id)
    second = await _occurrence(db, sample_user.id)

    links = await claim_attachments(db, sample_user.id, first.id, [attachment.id])
    assert [link.attachment_id for link in links] == [attachment.id]

    with pytest.raises(LookupError):
        await claim_attachments(db, sample_user.id, second.id, [attachment.id])


@pytest.mark.asyncio
async def test_health_claim_cannot_take_comment_owned_attachment(db, sample_user):
    from app.domains.comments.service import create_comment
    from app.domains.health.attachments import claim_attachments
    from app.domains.tasks.models import Task

    task = Task(user_id=sample_user.id, title="Task")
    db.add(task)
    await db.flush()
    attachment = await _uploaded_attachment(db, sample_user.id)
    await create_comment(
        db, sample_user.id, task.id, body=None, source="web", attachment_ids=[attachment.id]
    )

    with pytest.raises(LookupError):
        await claim_attachments(
            db, sample_user.id, (await _occurrence(db, sample_user.id)).id, [attachment.id]
        )


@pytest.mark.asyncio
async def test_metadata_updates_are_scoped_to_occurrence_owner(db, sample_user):
    from app.core.models import User
    from app.domains.health.attachments import claim_attachments, update_attachment_metadata

    attachment = await _uploaded_attachment(db, sample_user.id)
    link = (
        await claim_attachments(
            db, sample_user.id, (await _occurrence(db, sample_user.id)).id, [attachment.id]
        )
    )[0]
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    with pytest.raises(LookupError):
        await update_attachment_metadata(
            db, other.id, link.id, caption="forehead", body_area_note="left"
        )

    updated = await update_attachment_metadata(
        db, sample_user.id, link.id, caption="forehead", body_area_note="left"
    )
    assert (updated.caption, updated.body_area_note) == ("forehead", "left")


@pytest.mark.asyncio
async def test_delete_occurrence_attachments_keeps_storage_on_rollback(db, sample_user, fake_gcs):
    from app.domains.health.attachments import claim_attachments, delete_occurrence_attachments

    occurrence = await _occurrence(db, sample_user.id)
    attachment = await _uploaded_attachment(db, sample_user.id)
    await claim_attachments(db, sample_user.id, occurrence.id, [attachment.id])

    await delete_occurrence_attachments(db, sample_user.id, occurrence.id)
    await db.rollback()

    assert attachment.gcs_object not in fake_gcs.deleted


@pytest.mark.asyncio
async def test_dependency_context_discards_cleanup_after_explicit_rollback(
    db, sample_user, fake_gcs, monkeypatch
):
    from app.core import db as db_module
    from app.domains.health.attachments import claim_attachments, delete_occurrence_attachments

    @asynccontextmanager
    async def session_context():
        yield db

    monkeypatch.setattr(db_module, "async_session", lambda: session_context())
    async for session in db_module.get_db():
        occurrence = await _occurrence(session, sample_user.id)
        attachment = await _uploaded_attachment(session, sample_user.id)
        await claim_attachments(session, sample_user.id, occurrence.id, [attachment.id])
        object_key = attachment.gcs_object
        await delete_occurrence_attachments(session, sample_user.id, occurrence.id)
        await session.rollback()

    assert object_key not in fake_gcs.deleted


@pytest.mark.asyncio
async def test_delete_occurrence_attachments_deletes_storage_and_rows(db, sample_user, fake_gcs):
    from app.domains.comments.models import CommentAttachment
    from app.domains.health.attachments import claim_attachments, delete_occurrence_attachments
    from app.domains.health.models import HealthOccurrenceAttachment

    occurrence = await _occurrence(db, sample_user.id)
    attachment = await _uploaded_attachment(db, sample_user.id)
    await claim_attachments(db, sample_user.id, occurrence.id, [attachment.id])

    await delete_occurrence_attachments(db, sample_user.id, occurrence.id)
    await db.commit()

    assert attachment.gcs_object in fake_gcs.deleted
    assert (await db.execute(select(HealthOccurrenceAttachment))).scalars().all() == []
    assert (await db.execute(select(CommentAttachment))).scalars().all() == []


@pytest.mark.asyncio
async def test_delete_occurrence_attachments_cleans_rows_when_storage_fails(
    db, sample_user, fake_gcs, monkeypatch, caplog
):
    from app.domains.comments import storage
    from app.domains.comments.models import CommentAttachment
    from app.domains.health.attachments import claim_attachments, delete_occurrence_attachments
    from app.domains.health.models import HealthOccurrenceAttachment

    caplog.set_level(logging.WARNING, logger="app.domains.health.attachments")
    occurrence = await _occurrence(db, sample_user.id)
    attachment = await _uploaded_attachment(db, sample_user.id)
    await claim_attachments(db, sample_user.id, occurrence.id, [attachment.id])
    monkeypatch.setattr(
        storage, "delete_object", lambda _object: (_ for _ in ()).throw(RuntimeError("GCS down"))
    )

    await delete_occurrence_attachments(db, sample_user.id, occurrence.id)
    await db.commit()

    assert "GCS delete failed" in caplog.text
    assert (await db.execute(select(HealthOccurrenceAttachment))).scalars().all() == []
    assert (await db.execute(select(CommentAttachment))).scalars().all() == []
