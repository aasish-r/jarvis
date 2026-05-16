import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.comments import storage as comments_storage
from app.domains.comments.service import create_telegram_attachment

logger = logging.getLogger(__name__)


async def ingest_photos(
    db: AsyncSession,
    user_id: str,
    *,
    telegram_file_ids: list[str],
    client,
) -> list[str]:
    """Stream each Telegram photo to GCS and return the new CommentAttachment ids.

    Always uses image/jpeg as mime — Telegram returns JPEG for photo messages.
    A failure on a single file (oversized payload, network error, GCS error)
    is logged and skipped so the rest of the batch still succeeds.
    """
    attachment_ids: list[str] = []
    for file_id in telegram_file_ids:
        try:
            info = await client.get_file(file_id)
            if info is None or "file_path" not in info:
                logger.warning("getFile failed file_id=%s", file_id)
                continue
            data = await client.download_file(info["file_path"])
            a_id = str(uuid.uuid4())
            gcs_object = f"users/{user_id}/comments/{a_id}/{uuid.uuid4()}.jpg"
            comments_storage.upload_bytes(gcs_object=gcs_object, data=data, mime_type="image/jpeg")
            a = await create_telegram_attachment(
                db,
                user_id,
                id=a_id,
                gcs_object=gcs_object,
                mime_type="image/jpeg",
                size_bytes=len(data),
            )
            attachment_ids.append(a.id)
        except Exception:
            logger.warning("Photo ingest failed file_id=%s — skipping", file_id, exc_info=True)
            continue
    return attachment_ids
