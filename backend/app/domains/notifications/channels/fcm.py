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
    if settings.fcm_credentials_json:
        firebase_admin.initialize_app(credentials.Certificate(settings.fcm_credentials_json))
    else:
        firebase_admin.initialize_app()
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
    _ensure_initialised()
    data = {"title": title, "body": body, "url": deep_link, "kind": kind}
    if ref_id:
        data["slot_id"] = ref_id
    message = messaging.Message(
        data=data,
        token=token,
        android=messaging.AndroidConfig(priority="high"),
    )
    messaging.send(message, dry_run=False)
