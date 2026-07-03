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


async def send(token: str, *, title: str, body: str, deep_link: str) -> None:
    if not settings.fcm_credentials_json:
        logger.warning("FCM credentials not configured; skipping send")
        return
    _ensure_initialised()
    message = messaging.Message(
        notification=messaging.Notification(title=title, body=body),
        data={"url": deep_link},
        token=token,
    )
    messaging.send(message, dry_run=False)
