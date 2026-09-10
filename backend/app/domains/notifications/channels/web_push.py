from __future__ import annotations

import json

from pywebpush import WebPushException, webpush

from app.config import settings


class SubscriptionExpiredError(Exception):
    """Raised when the browser subscription is stale and should be deleted."""


SubscriptionExpired = SubscriptionExpiredError


async def send(
    subscription_json: str,
    *,
    title: str,
    body: str,
    deep_link: str,
    kind: str = "generic",
    ref_id: str | None = None,
) -> None:
    payload = json.dumps(
        {"title": title, "body": body, "url": deep_link, "kind": kind, "slot_id": ref_id}
    )
    try:
        webpush(
            subscription_info=json.loads(subscription_json),
            data=payload,
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=300,
            timeout=15,
        )
    except WebPushException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        if status_code in {404, 410}:
            raise SubscriptionExpired() from exc
        raise
