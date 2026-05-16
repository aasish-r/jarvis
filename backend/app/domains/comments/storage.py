"""GCS wrapper for comment image attachments.

All bytes flow directly between the browser/Telegram-bot worker and GCS via
short-lived signed URLs. The FastAPI process never holds image data.
"""

import logging
from datetime import UTC, datetime, timedelta

from google.cloud import storage as gcs

from app.config import settings

logger = logging.getLogger(__name__)

_client: gcs.Client | None = None


def _bucket_name() -> str:
    if not settings.gcs_comments_bucket:
        raise RuntimeError("GCS_COMMENTS_BUCKET is not configured")
    return settings.gcs_comments_bucket


def _get_bucket():
    global _client
    if _client is None:
        _client = gcs.Client()
    return _client.bucket(_bucket_name())


def sign_upload_url(*, gcs_object: str, mime_type: str, expires_seconds: int = 600) -> dict:
    blob = _get_bucket().blob(gcs_object)
    url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(seconds=expires_seconds),
        method="PUT",
        content_type=mime_type,
    )
    return {
        "url": url,
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
    }


def sign_view_url(*, gcs_object: str, expires_seconds: int = 600) -> dict:
    blob = _get_bucket().blob(gcs_object)
    url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(seconds=expires_seconds),
        method="GET",
    )
    return {
        "url": url,
        "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
    }


def stat_object(gcs_object: str) -> dict | None:
    blob = _get_bucket().blob(gcs_object)
    if not blob.exists():
        return None
    blob.reload()
    return {"size_bytes": blob.size, "mime_type": blob.content_type}


def delete_object(gcs_object: str) -> None:
    blob = _get_bucket().blob(gcs_object)
    if blob.exists():
        blob.delete()


def upload_bytes(*, gcs_object: str, data: bytes, mime_type: str) -> None:
    blob = _get_bucket().blob(gcs_object)
    blob.upload_from_string(data, content_type=mime_type)
