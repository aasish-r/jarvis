from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


class _FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


@pytest.mark.asyncio
async def test_web_push_send_calls_pywebpush_with_json_payload():
    from app.domains.notifications.channels import web_push

    with patch.object(web_push, "webpush", MagicMock()) as mocked:
        await web_push.send(
            '{"endpoint":"https://x","keys":{"p256dh":"a","auth":"b"}}',
            title="t",
            body="b",
            deep_link="/planner",
        )

    sent = mocked.call_args.kwargs["data"]
    assert '"title": "t"' in sent
    assert '"url": "/planner"' in sent


@pytest.mark.asyncio
async def test_web_push_send_raises_subscription_expired_on_410():
    from pywebpush import WebPushException

    from app.domains.notifications.channels import web_push
    from app.domains.notifications.channels.web_push import SubscriptionExpired

    err = WebPushException("gone", response=_FakeResponse(410))
    with (
        patch.object(web_push, "webpush", MagicMock(side_effect=err)),
        pytest.raises(SubscriptionExpired),
    ):
        await web_push.send("{}", title="t", body="b", deep_link="/p")


@pytest.mark.asyncio
async def test_fcm_send_builds_message_with_notification_and_url_data():
    from app.config import settings
    from app.domains.notifications.channels import fcm

    settings.fcm_credentials_json = "/tmp/fake-fcm.json"
    with patch.object(fcm, "messaging", MagicMock()) as messaging:
        messaging.Message = MagicMock()
        messaging.Notification = MagicMock()
        messaging.send = MagicMock(return_value="msg-id")
        with patch.object(fcm, "_ensure_initialised", MagicMock()):
            await fcm.send("device-token", title="t", body="b", deep_link="/planner")

    kwargs = messaging.Message.call_args.kwargs
    assert kwargs["token"] == "device-token"
    assert kwargs["data"] == {"url": "/planner"}
