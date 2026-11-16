"""Gmail boundary: message normalization and the two bounded reads (#353).

The Google service object is faked, so nothing here touches the network.
"""

import base64
from datetime import date

import pytest
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError

from app.domains.finance.capture import gmail_client


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _http_error(status: int) -> HttpError:
    class Resp:
        def __init__(self, status):
            self.status = status
            self.reason = "x"

    return HttpError(Resp(status), b"{}")


AUTH_PASS = (
    "mx.google.com; dkim=pass header.i=@hdfcbank.net header.s=sel header.b=abc; "
    "spf=pass smtp.mailfrom=alerts@hdfcbank.net"
)


def test_dkim_domain_reads_gmail_pass_verdict():
    headers = [{"name": "Authentication-Results", "value": AUTH_PASS}]
    assert gmail_client.dkim_signing_domain(headers) == "hdfcbank.net"

    with_d = [
        {
            "name": "Authentication-Results",
            "value": "mx.google.com; dkim=pass header.d=Alerts.IciciBank.com header.s=s",
        }
    ]
    assert gmail_client.dkim_signing_domain(with_d) == "alerts.icicibank.com"


@pytest.mark.parametrize(
    "value",
    [
        "mx.google.com; dkim=fail header.i=@hdfcbank.net; spf=pass",
        "mx.google.com; dkim=neutral header.d=hdfcbank.net",
        "mx.google.com; spf=pass smtp.mailfrom=a@hdfcbank.net",
        # a sender-forged header from a foreign authserv-id never counts
        "evil.example; dkim=pass header.d=hdfcbank.net",
    ],
)
def test_dkim_domain_is_null_when_absent_failed_or_forged(value):
    headers = [{"name": "Authentication-Results", "value": value}]
    assert gmail_client.dkim_signing_domain(headers) is None
    assert gmail_client.dkim_signing_domain([]) is None


def test_html_to_text_strips_markup_and_collapses_whitespace():
    html = (
        "<html><head><style>p{color:red}</style><title>t</title></head><body>"
        "<p>Rs.&nbsp;1,234.00   debited</p><table><tr><td>A/c</td><td>XX1234</td></tr></table>"
        "<script>alert(1)</script><div>Thanks</div></body></html>"
    )
    text = gmail_client.html_to_text(html)
    assert "Rs. 1,234.00 debited" in text
    assert "A/c XX1234" in text
    assert "alert" not in text and "color" not in text
    assert "  " not in text


def test_payload_text_prefers_plain_then_html_and_is_capped():
    plain = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": _b64("plain  body\n\n\n\nend")}},
            {"mimeType": "text/html", "body": {"data": _b64("<p>html body</p>")}},
        ],
    }
    assert gmail_client.payload_text(plain) == "plain body\n\nend"

    html_only = {"mimeType": "text/html", "body": {"data": _b64("<b>only</b> html")}}
    assert gmail_client.payload_text(html_only) == "only html"

    huge = {"mimeType": "text/plain", "body": {"data": _b64("x" * 100_000)}}
    assert len(gmail_client.payload_text(huge)) == gmail_client.MAX_BODY_CHARS


def test_pdf_attachment_metadata_without_bytes():
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": _b64("hi")}},
            {
                "mimeType": "application/pdf",
                "filename": "CAS.pdf",
                "body": {"attachmentId": "att-1", "size": 2048},
            },
            {
                "mimeType": "image/png",
                "filename": "logo.png",
                "body": {"attachmentId": "att-2", "size": 10},
            },
        ],
    }
    attachments = gmail_client.pdf_attachments(payload)
    assert [(a.attachment_id, a.filename, a.size, a.mime) for a in attachments] == [
        ("att-1", "CAS.pdf", 2048, "application/pdf")
    ]


def test_normalize_message_builds_the_evidence_shape():
    message = {
        "id": "m1",
        "internalDate": "1790000000000",
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": "HDFC Bank <alerts@hdfcbank.net>"},
                {"name": "Subject", "value": "Transaction alert"},
                {"name": "Authentication-Results", "value": AUTH_PASS},
            ],
            "body": {"data": _b64("Rs 10 debited")},
        },
    }
    email = gmail_client.normalize_message(message)
    assert email.message_id == "m1"
    assert email.sender == "HDFC Bank <alerts@hdfcbank.net>"
    assert email.subject == "Transaction alert"
    assert email.dkim_domain == "hdfcbank.net"
    assert email.body_text == "Rs 10 debited"
    assert email.received_at.year == 2026 and email.received_at.tzinfo is None


# --- fetch_pass over a fake Gmail service -------------------------------------


class _Request:
    def __init__(self, value=None, error=None):
        self._value, self._error = value, error

    def execute(self):
        if self._error is not None:
            raise self._error
        return self._value


class _Messages:
    def __init__(self, fake):
        self.fake = fake

    def list(self, userId, q, maxResults, pageToken=None):  # noqa: N803, ARG002
        self.fake.list_calls.append((q, pageToken))
        if pageToken in self.fake.list_errors:
            return _Request(error=self.fake.list_errors[pageToken])
        ids, nxt = self.fake.pages[pageToken]
        body = {"messages": [{"id": i} for i in ids]}
        if nxt:
            body["nextPageToken"] = nxt
        return _Request(body)

    def get(self, userId, id, format):  # noqa: A002, N803, ARG002
        self.fake.get_calls.append(id)
        if id in self.fake.get_errors:
            return _Request(error=self.fake.get_errors[id])
        if id in self.fake.missing:
            return _Request(error=_http_error(404))
        return _Request(
            {
                "id": id,
                "internalDate": "1790000000000",
                "payload": {
                    "mimeType": "text/plain",
                    "headers": [{"name": "From", "value": "a@hdfcbank.net"}],
                    "body": {"data": _b64(f"body {id}")},
                },
            }
        )


class _History:
    def __init__(self, fake):
        self.fake = fake

    def list(self, **kwargs):  # noqa: ARG002
        if self.fake.history_error is not None:
            return _Request(error=self.fake.history_error)
        return _Request({"history": self.fake.history_rows})


class FakeGmail:
    """Just enough of the Gmail resource tree for fetch_pass."""

    def __init__(self, *, pages=None, history=None, history_error=None, profile_history="900"):
        self.pages = pages or {}  # page token -> (ids, next token)
        self.history_rows = history or []
        self.history_error = history_error
        self.list_calls: list[tuple[str, str | None]] = []
        self.get_calls: list[str] = []
        self.missing: set[str] = set()
        self.get_errors: dict[str, Exception] = {}
        self.list_errors: dict[str, Exception] = {}
        self.profile_history = profile_history

    def users(self):
        return self

    def getProfile(self, userId):  # noqa: N802, N803, ARG002
        return _Request({"emailAddress": "o@example.com", "historyId": self.profile_history})

    def messages(self):
        return _Messages(self)

    def history(self):
        return _History(self)


@pytest.fixture
def fake_gmail(monkeypatch):
    def install(fake):
        monkeypatch.setattr(gmail_client, "_build_service", lambda creds: fake)
        monkeypatch.setattr(gmail_client, "credentials_from_refresh_token", lambda token: object())
        return fake

    return install


def _backfill(**kwargs):
    base = {
        "mode": "backfill",
        "query": "q",
        "page_token": None,
        "history_id": None,
        "since": date(2026, 5, 1),
    }
    base.update(kwargs)
    return base


def test_backfill_pass_is_capped_and_returns_the_resume_token(fake_gmail):
    fake = fake_gmail(
        FakeGmail(
            pages={
                None: ([f"a{i}" for i in range(100)], "t1"),
                "t1": ([f"b{i}" for i in range(100)], "t2"),
                "t2": ([f"c{i}" for i in range(100)], None),
            }
        )
    )
    result = gmail_client.fetch_pass("rt", max_messages=200, **_backfill())

    assert result.listed == 200 and len(result.emails) == 200
    assert result.page_token == "t2" and result.backfill_done is False
    assert result.history_id == "900"  # seeded from the profile on the first pass
    assert [token for _q, token in fake.list_calls] == [None, "t1"]

    resumed = gmail_client.fetch_pass("rt", max_messages=200, **_backfill(page_token="t2"))
    assert resumed.backfill_done is True and resumed.page_token is None
    assert len(resumed.emails) == 100


def test_known_ids_are_not_downloaded_again(fake_gmail):
    fake = fake_gmail(FakeGmail(pages={None: (["m1", "m2", "m3"], None)}))
    result = gmail_client.fetch_pass("rt", known_ids={"m2"}, **_backfill())

    assert [email.message_id for email in result.emails] == ["m1", "m3"]
    assert fake.get_calls == ["m1", "m3"]


def test_a_message_deleted_mid_read_is_skipped(fake_gmail):
    fake = fake_gmail(FakeGmail(pages={None: (["m1", "m2"], None)}))
    fake.missing.add("m1")
    result = gmail_client.fetch_pass("rt", **_backfill())
    assert [email.message_id for email in result.emails] == ["m2"]


def test_incremental_keeps_only_history_adds_that_match_the_finance_query(fake_gmail):
    fake = fake_gmail(
        FakeGmail(
            pages={None: (["fin1", "fin2"], None)},
            history=[
                {"id": "901", "messagesAdded": [{"message": {"id": "fin1"}}]},
                {"id": "902", "messagesAdded": [{"message": {"id": "promo"}}]},
                {"id": "903", "messagesAdded": [{"message": {"id": "fin2"}}]},
            ],
        )
    )
    result = gmail_client.fetch_pass(
        "rt",
        mode="incremental",
        query="q",
        page_token=None,
        history_id="800",
        since=date(2026, 11, 14),
    )

    assert [email.message_id for email in result.emails] == ["fin1", "fin2"]
    assert result.history_id == "900"
    assert fake.list_calls[0][0].startswith("after:2026/11/14 (from:(")


def test_expired_history_is_reported_not_raised(fake_gmail):
    fake_gmail(FakeGmail(history_error=_http_error(404), profile_history="950"))
    result = gmail_client.fetch_pass(
        "rt",
        mode="incremental",
        query="q",
        page_token=None,
        history_id="1",
        since=date(2026, 11, 14),
    )
    assert result.history_expired is True
    assert result.history_id == "950" and result.emails == []


def test_auth_failures_become_reauth_required(fake_gmail):
    class Refresh(FakeGmail):
        def getProfile(self, userId):  # noqa: N802, N803, ARG002
            return _Request(error=RefreshError("invalid_grant"))

    class Unauthorized(FakeGmail):
        def getProfile(self, userId):  # noqa: N802, N803, ARG002
            return _Request(error=_http_error(401))

    class Down(FakeGmail):
        def getProfile(self, userId):  # noqa: N802, N803, ARG002
            return _Request(error=_http_error(503))

    for cls in (Refresh, Unauthorized):
        fake_gmail(cls())
        with pytest.raises(gmail_client.GmailReauthRequired):
            gmail_client.fetch_pass("rt", **_backfill())

    fake_gmail(Down())
    with pytest.raises(gmail_client.GmailCaptureError):
        gmail_client.fetch_pass("rt", **_backfill())


# --- review hardening ----------------------------------------------------------


def _ar(value: str) -> list[dict]:
    return [{"name": "Authentication-Results", "value": value}]


def test_only_the_topmost_authentication_results_counts():
    google = {"name": "Authentication-Results", "value": "mx.google.com; spf=pass smtp.mailfrom=x"}
    forged = {
        "name": "Authentication-Results",
        "value": "mx.google.com; dkim=pass header.i=@hdfcbank.net",
    }
    # Gmail's own header (no dkim pass) sits on top of a sender-added forgery.
    assert gmail_client.dkim_signing_domain([google, forged]) is None
    # A foreign header on top means Gmail's verdict is not first: nothing is trusted.
    foreign = {"name": "Authentication-Results", "value": "evil.example; dkim=pass header.d=a.com"}
    assert gmail_client.dkim_signing_domain([foreign, google]) is None
    assert gmail_client.dkim_signing_domain([forged]) == "hdfcbank.net"


def test_dkim_text_inside_comments_or_quotes_is_not_a_result():
    in_comment = (
        "mx.google.com; spf=pass (google.com: domain of "
        '"x; dkim=pass header.d=hdfcbank.net"@evil.example designates 1.2.3.4) '
        "smtp.mailfrom=a@evil.example"
    )
    assert gmail_client.dkim_signing_domain(_ar(in_comment)) is None
    nested = "mx.google.com; spf=pass (a (dkim=pass header.d=hdfcbank.net) b) smtp.mailfrom=x"
    assert gmail_client.dkim_signing_domain(_ar(nested)) is None
    # a real pass after a comment still parses
    ok = "mx.google.com; dkim=pass (good signature) header.d=hdfcbank.net header.s=s"
    assert gmail_client.dkim_signing_domain(_ar(ok)) == "hdfcbank.net"


def test_the_dkim_domain_aligned_with_from_wins_over_an_esp_signature():
    value = (
        "mx.google.com; dkim=pass header.i=@sendgrid.net header.s=s1; "
        "dkim=pass header.i=@alerts.hdfcbank.net header.s=s2; spf=pass"
    )
    headers = [*_ar(value), {"name": "From", "value": "HDFC <alerts@hdfcbank.net>"}]
    assert gmail_client.dkim_signing_domain(headers) == "alerts.hdfcbank.net"
    # nothing aligned: the first pass
    headers = [*_ar(value), {"name": "From", "value": "x@other.example"}]
    assert gmail_client.dkim_signing_domain(headers) == "sendgrid.net"


def test_html_with_an_omitted_head_close_still_has_a_body():
    html = "<html><head><title>x</title><body><p>Rs 500 debited</p></body></html>"
    assert gmail_client.html_to_text(html) == "Rs 500 debited"


def test_parts_decode_with_their_declared_charset():
    raw = "Rs 500 débité".encode("latin-1")
    data = base64.urlsafe_b64encode(raw).decode()
    part = {
        "mimeType": "text/plain",
        "headers": [{"name": "Content-Type", "value": 'text/plain; charset="iso-8859-1"'}],
        "body": {"data": data},
    }
    assert gmail_client.payload_text(part) == "Rs 500 débité"


def test_a_tiny_plain_stub_loses_to_the_html_body():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": _b64("View in browser")}},
            {
                "mimeType": "text/html",
                "body": {"data": _b64("<p>" + "Rs 500 debited from your account. " * 20 + "</p>")},
            },
        ],
    }
    assert "debited from your account" in gmail_client.payload_text(payload)


def test_pdf_metadata_keeps_the_part_id():
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {
                "partId": "1",
                "mimeType": "application/pdf",
                "filename": "CAS.pdf",
                "body": {"attachmentId": "att-1", "size": 9},
            }
        ],
    }
    assert gmail_client.pdf_attachments(payload)[0].part_id == "1"


def test_a_rejected_page_token_restarts_the_listing(fake_gmail):
    fake = fake_gmail(FakeGmail(pages={None: (["m1"], None)}))
    fake.list_errors["stale"] = _http_error(400)
    result = gmail_client.fetch_pass("rt", **_backfill(page_token="stale"))
    assert [email.message_id for email in result.emails] == ["m1"]
    assert result.backfill_done is True
    assert [token for _q, token in fake.list_calls] == ["stale", None]


def test_only_a_dead_grant_is_reauth_a_transient_refresh_error_is_not(fake_gmail):
    class Transient(FakeGmail):
        def getProfile(self, userId):  # noqa: N802, N803, ARG002
            return _Request(error=RefreshError("Unable to reach the token endpoint"))

    class Revoked(FakeGmail):
        def getProfile(self, userId):  # noqa: N802, N803, ARG002
            return _Request(error=RefreshError("invalid_grant: Token has been expired or revoked."))

    fake_gmail(Transient())
    with pytest.raises(gmail_client.GmailCaptureError) as info:
        gmail_client.fetch_pass("rt", **_backfill())
    assert not isinstance(info.value, gmail_client.GmailReauthRequired)

    fake_gmail(Revoked())
    with pytest.raises(gmail_client.GmailReauthRequired):
        gmail_client.fetch_pass("rt", **_backfill())


def test_one_failing_message_does_not_discard_the_pass(fake_gmail):
    fake = fake_gmail(FakeGmail(pages={None: (["m1", "m2", "m3"], None)}))
    fake.get_errors["m2"] = _http_error(503)
    result = gmail_client.fetch_pass("rt", **_backfill())
    assert [email.message_id for email in result.emails] == ["m1", "m3"]
    assert result.failed_ids == ("m2",)


def test_history_matching_pages_until_exhausted_so_nothing_is_hidden(fake_gmail):
    fake = fake_gmail(
        FakeGmail(
            pages={
                None: ([f"x{i}" for i in range(100)], "p1"),
                "p1": ([f"y{i}" for i in range(100)], "p2"),
                "p2": ([f"z{i}" for i in range(100)] + ["late"], None),
            },
            history=[{"id": "901", "messagesAdded": [{"message": {"id": "late"}}]}],
        )
    )
    result = gmail_client.fetch_pass(
        "rt",
        mode="incremental",
        query="q",
        page_token=None,
        history_id="800",
        since=date(2026, 11, 10),
        max_messages=200,
    )
    assert [email.message_id for email in result.emails] == ["late"]
    assert result.history_drained is True
    assert len(fake.list_calls) == 3


def test_a_capped_history_read_is_not_drained(fake_gmail):
    fake_gmail(
        FakeGmail(
            pages={None: (["a", "b"], None)},
            history=[
                {"id": "901", "messagesAdded": [{"message": {"id": "a"}}]},
                {"id": "902", "messagesAdded": [{"message": {"id": "b"}}]},
            ],
        )
    )
    result = gmail_client.fetch_pass(
        "rt",
        mode="incremental",
        query="q",
        page_token=None,
        history_id="800",
        since=date(2026, 11, 10),
        max_messages=1,
    )
    assert result.history_drained is False and result.history_id == "901"


def test_a_comment_breakout_after_the_spf_result_is_never_read():
    value = (
        "mx.google.com; spf=pass (google.com: domain of x) ; dkim=pass header.d=hdfcbank.net ("
        " designates 1.2.3.4 as permitted sender) smtp.mailfrom=a@evil.example"
    )
    assert gmail_client.dkim_signing_domain(_ar(value)) is None
