"""GCS wrapper for comment image attachments.

All bytes flow directly between the browser/Telegram-bot worker and GCS via
short-lived signed URLs. The FastAPI process never holds image data.

Signing on a GCE VM
-------------------
Application Default Credentials on a GCE VM come from the metadata server and
have NO local private key. ``blob.generate_signed_url(version="v4")`` therefore
cannot sign with the credentials object directly. The supported workaround is
to mint the signature via the IAM ``signBlob`` API by passing both
``service_account_email`` and ``access_token`` to ``generate_signed_url``. That
requires the calling identity to hold ``roles/iam.serviceAccountTokenCreator``
on itself (granted in deploy/terraform/iam.tf via ``vm_self_token_creator``).

Local dev with a service-account JSON key file works without this branch — the
key file carries a private key and ``generate_signed_url`` signs locally. We
detect that case via ``hasattr(creds, "signer")``.
"""

import logging
from datetime import UTC, datetime, timedelta

import google.auth
from google.auth.transport import requests as google_requests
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


def _signing_kwargs() -> dict:
    """Extra kwargs for generate_signed_url so it works on a GCE VM.

    On metadata-server credentials we route signing through IAM signBlob by
    supplying ``service_account_email`` + ``access_token``. On any credentials
    that already carry a private key (service-account JSON, user creds with a
    key) we return an empty dict and let the library sign locally.
    """
    creds, _ = google.auth.default()

    # Service-account JSON keys expose a Signer. Local in-process signing is
    # cheaper than a round-trip to IAM signBlob — let the library handle it.
    if hasattr(creds, "signer") and not _is_metadata_creds(creds):
        return {}

    # Metadata-server creds need an OAuth token refreshed against the metadata
    # endpoint. Refresh once per call — tokens are short-lived but the URL
    # itself is short-lived too, so the cost is negligible.
    creds.refresh(google_requests.Request())

    sa_email = getattr(creds, "service_account_email", None)
    if not sa_email:
        # Fall back to letting the library try local signing; it will raise a
        # clear error if it really has no key. This path mostly hits in tests
        # that monkeypatch _get_bucket and never reach here.
        return {}

    return {
        "service_account_email": sa_email,
        "access_token": creds.token,
    }


def _is_metadata_creds(creds) -> bool:
    # google.auth.compute_engine.Credentials is what ADC resolves to on a GCE
    # VM. Importing the class directly would tie us to a private path; checking
    # the module name is robust across google-auth versions.
    return type(creds).__module__.startswith("google.auth.compute_engine")


def sign_upload_url(*, gcs_object: str, mime_type: str, expires_seconds: int = 600) -> dict:
    blob = _get_bucket().blob(gcs_object)
    url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(seconds=expires_seconds),
        method="PUT",
        content_type=mime_type,
        **_signing_kwargs(),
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
        **_signing_kwargs(),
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
