"""Gmail boundary: one attachment's bytes on demand (#359).

The Google service object is faked, so nothing here touches the network.
"""

import base64

import pytest
from googleapiclient.errors import HttpError

from app.domains.finance.capture import gmail_client


def _http_error(status: int) -> HttpError:
    class Resp:
        def __init__(self, status):
            self.status = status
            self.reason = "x"

    return HttpError(Resp(status), b"{}")


class _Request:
    def __init__(self, value=None, error=None):
        self._value, self._error = value, error

    def execute(self):
        if self._error is not None:
            raise self._error
        return self._value


class _AttachmentGmail:
    """Messages + attachments only: ids in ``valid`` answer, others 404."""

    def __init__(self, data: bytes, *, valid: set[str], fresh_id: str = "fresh-id"):
        self.data = data
        self.valid = valid
        self.fresh_id = fresh_id
        self.calls: list[tuple[str, str]] = []

    def users(self):
        return self

    def messages(self):
        return self

    def attachments(self):
        fake = self

        class _Attachments:
            def get(self, userId, messageId, id):  # noqa: A002, N803, ARG002
                fake.calls.append(("attachments.get", id))
                if id not in fake.valid:
                    return _Request(error=_http_error(404))
                encoded = base64.urlsafe_b64encode(fake.data).decode().rstrip("=")
                return _Request({"data": encoded, "size": len(fake.data)})

        return _Attachments()

    def get(self, userId, id, format):  # noqa: A002, N803, ARG002
        self.calls.append(("messages.get", id))
        return _Request(
            {
                "id": id,
                "payload": {
                    "partId": "",
                    "parts": [
                        {"partId": "0", "mimeType": "text/plain", "body": {"data": "aGk"}},
                        {
                            "partId": "1",
                            "mimeType": "application/pdf",
                            "filename": "CAS.pdf",
                            "body": {"attachmentId": self.fresh_id, "size": 9},
                        },
                    ],
                },
            }
        )


@pytest.fixture
def fake_gmail(monkeypatch):
    def install(fake):
        monkeypatch.setattr(gmail_client, "_build_service", lambda creds: fake)
        monkeypatch.setattr(gmail_client, "credentials_from_refresh_token", lambda token: object())
        return fake

    return install


def test_fetch_attachment_decodes_the_bytes(fake_gmail):
    fake = fake_gmail(_AttachmentGmail(b"%PDF-1.7 bytes", valid={"att-1"}))
    assert gmail_client.fetch_attachment("t", "m1", "att-1", part_id="1") == b"%PDF-1.7 bytes"
    assert fake.calls == [("attachments.get", "att-1")]


def test_a_stale_attachment_id_is_found_again_by_part_id(fake_gmail):
    fake = fake_gmail(_AttachmentGmail(b"%PDF fresh", valid={"fresh-id"}))
    assert gmail_client.fetch_attachment("t", "m1", "stale", part_id="1") == b"%PDF fresh"
    assert fake.calls == [
        ("attachments.get", "stale"),
        ("messages.get", "m1"),
        ("attachments.get", "fresh-id"),
    ]


def test_a_stale_id_without_a_part_id_is_not_found(fake_gmail):
    fake_gmail(_AttachmentGmail(b"x", valid=set()))
    with pytest.raises(gmail_client.GmailNotFound):
        gmail_client.fetch_attachment("t", "m1", "stale")


def test_a_revoked_grant_is_reauth_not_a_retry(fake_gmail):
    fake = _AttachmentGmail(b"x", valid=set())
    fake.attachments = lambda: type(
        "A", (), {"get": lambda self, **kw: _Request(error=_http_error(401))}
    )()
    fake_gmail(fake)
    with pytest.raises(gmail_client.GmailReauthRequired):
        gmail_client.fetch_attachment("t", "m1", "att-1", part_id="1")
    assert fake.calls == []  # never re-read the message on a 401


def test_an_oversized_attachment_is_refused(fake_gmail, monkeypatch):
    monkeypatch.setattr(gmail_client, "MAX_ATTACHMENT_BYTES", 4)
    fake_gmail(_AttachmentGmail(b"0123456789abcdef", valid={"att-1"}))
    with pytest.raises(gmail_client.GmailCaptureError):
        gmail_client.fetch_attachment("t", "m1", "att-1")
