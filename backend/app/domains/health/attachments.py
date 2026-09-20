import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.comments import storage
from app.domains.comments.models import CommentAttachment
from app.domains.health.models import HealthOccurrence, HealthOccurrenceAttachment

logger = logging.getLogger(__name__)


def _delete_storage(gcs_object: str) -> None:
    try:
        storage.delete_object(gcs_object)
    except Exception:
        logger.warning("GCS delete failed object=%s", gcs_object, exc_info=True)


async def claim_attachments(
    db: AsyncSession, user_id: str, occurrence_id: str, attachment_ids: list[str]
) -> list[HealthOccurrenceAttachment]:
    if not attachment_ids:
        return []

    occurrence = await db.scalar(
        select(HealthOccurrence).where(
            HealthOccurrence.id == occurrence_id, HealthOccurrence.user_id == user_id
        )
    )
    if occurrence is None:
        raise LookupError(f"Occurrence not found: {occurrence_id}")

    result = await db.execute(
        select(CommentAttachment).where(
            CommentAttachment.id.in_(attachment_ids),
            CommentAttachment.user_id == user_id,
            CommentAttachment.uploaded.is_(True),
            CommentAttachment.comment_id.is_(None),
            ~CommentAttachment.id.in_(select(HealthOccurrenceAttachment.attachment_id)),
        )
    )
    attachments = {attachment.id: attachment for attachment in result.scalars()}
    if len(attachments) != len(attachment_ids):
        raise LookupError("One or more attachments not found or already attached")

    links = [
        HealthOccurrenceAttachment(occurrence_id=occurrence.id, attachment_id=attachment_id)
        for attachment_id in attachment_ids
    ]
    db.add_all(links)
    await db.flush()
    return links


async def update_attachment_metadata(
    db: AsyncSession,
    user_id: str,
    attachment_link_id: str,
    *,
    caption: str | None,
    body_area_note: str | None,
) -> HealthOccurrenceAttachment:
    link = await db.scalar(
        select(HealthOccurrenceAttachment)
        .join(HealthOccurrence)
        .where(
            HealthOccurrenceAttachment.id == attachment_link_id,
            HealthOccurrence.user_id == user_id,
        )
    )
    if link is None:
        raise LookupError(f"Attachment link not found: {attachment_link_id}")
    link.caption = caption
    link.body_area_note = body_area_note
    await db.flush()
    write_effect(EffectResource.health)
    return link


async def delete_occurrence_attachments(db: AsyncSession, user_id: str, occurrence_id: str) -> None:
    result = await db.execute(
        select(HealthOccurrenceAttachment, CommentAttachment)
        .join(HealthOccurrence)
        .join(CommentAttachment, CommentAttachment.id == HealthOccurrenceAttachment.attachment_id)
        .where(
            HealthOccurrenceAttachment.occurrence_id == occurrence_id,
            HealthOccurrence.user_id == user_id,
        )
    )
    for link, attachment in result.all():
        db.info.setdefault("post_commit_callbacks", []).append(
            lambda gcs_object=attachment.gcs_object: _delete_storage(gcs_object)
        )
        await db.delete(link)
        await db.delete(attachment)
    await db.flush()
