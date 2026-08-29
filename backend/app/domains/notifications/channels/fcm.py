from __future__ import annotations

import logging

import firebase_admin
from firebase_admin import credentials, messaging

from app.config import settings

logger = logging.getLogger(__name__)
_initialised = False


def _ensure_initialised() -> None:
    global _initialised
    if _initialised:
        return
    firebase_admin.initialize_app(credentials.Certificate(settings.fcm_credentials_json))
    _initialised = True


async def send(
    token: str,
    *,
    title: str,
    body: str,
    deep_link: str,
    kind: str = "generic",
    ref_id: str | None = None,
) -> None:
    if not settings.fcm_credentials_json:
        logger.warning("FCM credentials not configured; skipping send")
        return
    _ensure_initialised()
    data = {"title": title, "body": body, "url": deep_link, "kind": kind}
    if ref_id:
        data["slot_id"] = ref_id
    message = messaging.Message(
        data=data,
        token=token,
    )
    messaging.send(message, dry_run=False)
