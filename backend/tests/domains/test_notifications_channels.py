from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


class _FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


def test_fcm_uses_application_default_credentials_when_no_key_file_is_configured():
    from app.config import settings
    from app.domains.notifications.channels import fcm

    settings.fcm_credentials_json = ""
    fcm._initialised = False
    with patch.object(fcm.firebase_admin, "initialize_app") as initialise:
        fcm._ensure_initialised()

    initialise.assert_called_once_with()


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
    assert mocked.call_args.kwargs["ttl"] == 300
    assert mocked.call_args.kwargs["timeout"] == 15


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
async def test_fcm_send_builds_data_only_message_with_slot_action_context():
    from app.config import settings
    from app.domains.notifications.channels import fcm

    settings.fcm_credentials_json = "/tmp/fake-fcm.json"
    with patch.object(fcm, "messaging", MagicMock()) as messaging:
        messaging.Message = MagicMock()
        messaging.send = MagicMock(return_value="msg-id")
        with patch.object(fcm, "_ensure_initialised", MagicMock()):
            await fcm.send(
                "device-token",
                title="t",
                body="b",
                deep_link="/planner?slot_id=s1",
                kind="slot_start",
                ref_id="s1",
            )

    kwargs = messaging.Message.call_args.kwargs
    assert kwargs["token"] == "device-token"
    assert "notification" not in kwargs
    assert kwargs["data"] == {
        "title": "t",
        "body": "b",
        "url": "/planner?slot_id=s1",
        "kind": "slot_start",
        "slot_id": "s1",
    }
    messaging.AndroidConfig.assert_called_once_with(priority="high")
