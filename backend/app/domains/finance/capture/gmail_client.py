"""The one Google Gmail boundary for finance evidence (ADR-0055).

No other module in ``app/`` may import ``googleapiclient``/``google_auth_oauthlib``
for finance; the Calendar boundary is the separate ``domains/gcal/client.py``.
This module owns the OAuth helpers for the *separate finance connection* (same
OAuth client, only ``gmail.readonly``) and the two bounded reads the sync uses:

* **backfill**: page ``messages.list`` over the Jarvis-composed query, newest
  first, a capped number of messages per pass, resuming from a page token;
* **incremental**: ``users.history.list`` from the stored history id, keeping
  only the added messages that match the same finance query. An expired history
  (404) is reported so the service can fall back to a capped query re-scan.

It is deliberately dumb: it returns normalized emails, never touches the
database, never logs bodies, and raises typed errors for the service layer to
translate into the connection lifecycle. Blocking; call via a thread.
"""

from __future__ import annotations

import base64
import logging
import re
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import settings
from app.domains.finance.capture.gmail_query import after_clause, content_query

logger = logging.getLogger(__name__)

GMAIL_SCOPES: list[str] = ["https://www.googleapis.com/auth/gmail.readonly"]

# One pass lists at most this many messages (a bound on API calls and on the
# rows one scheduler pass writes); the next pass resumes from the saved cursor.
DEFAULT_MAX_MESSAGES = 200
_PAGE_SIZE = 100

# A body is capped before encryption: enough for extraction, far below "store
# the mailbox". The cap is applied here, before storage, never by a parser.
MAX_BODY_CHARS = 32_000

_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SPACES_RE = re.compile(r"[ \t\r\f\v ]+")
_DKIM_PASS_RE = re.compile(r"\bdkim=pass\b(?P<rest>[^;]*)", re.IGNORECASE)
_HEADER_D_RE = re.compile(r"\bheader\.d=([A-Za-z0-9.\-]+)", re.IGNORECASE)
_HEADER_I_RE = re.compile(r"\bheader\.i=@?(?:[^@\s;]*@)?([A-Za-z0-9.\-]+)", re.IGNORECASE)
# Only Gmail's own verdict counts; a sender can forge extra Authentication-Results.
_TRUSTED_AUTHSERV = "mx.google.com"


class GmailCaptureError(Exception):
    """A non-auth failure while reading Gmail (transport, malformed)."""


class GmailReauthRequired(Exception):  # noqa: N818 - mirrors the gcal seam name
    """Refresh failed or Gmail returned 401; the connection needs re-consent."""


class GmailNotFound(GmailCaptureError):  # noqa: N818 - a signal, not a failure
    """Gmail answered 404: an expired history id, or a message deleted mid-read."""


@dataclass(frozen=True)
class AttachmentMeta:
    """PDF attachment metadata only; the bytes are fetched on demand later."""

    attachment_id: str
    filename: str
    size: int
    mime: str


@dataclass(frozen=True)
class FetchedEmail:
    """One normalized email (no database identity yet)."""

    message_id: str
    sender: str
    subject: str
    received_at: datetime  # naive UTC, the schema's timestamp convention
    body_text: str
    dkim_domain: str | None = None
    attachments: tuple[AttachmentMeta, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class FetchResult:
    """One pass's emails plus the cursor the next pass starts from.

    ``page_token`` is the next backfill page (``None`` once the listing is
    exhausted); ``history_id`` is the watermark to store; ``history_expired``
    asks the service to re-scan by query instead.
    """

    emails: list[FetchedEmail]
    page_token: str | None = None
    history_id: str | None = None
    backfill_done: bool = False
    history_expired: bool = False
    listed: int = 0


# --- OAuth --------------------------------------------------------------------


def _client_config() -> dict:
    """Inline OAuth client config (never read a client-secret file at runtime)."""
    return {
        "web": {
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.finance_google_redirect_uri],
        }
    }


def build_authorization_url(state: str) -> str:
    """The consent URL for the *finance* Gmail grant only.

    PKCE is disabled for the same two-request reason as the Calendar flow: the
    auto-generated verifier cannot survive the redirect. CSRF is the signed
    state JWT.
    """
    flow = Flow.from_client_config(
        _client_config(),
        scopes=GMAIL_SCOPES,
        redirect_uri=settings.finance_google_redirect_uri,
        autogenerate_code_verifier=False,
    )
    auth_url, _state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        state=state,
    )
    return auth_url


def exchange_code(code: str) -> Credentials:
    flow = Flow.from_client_config(
        _client_config(),
        scopes=GMAIL_SCOPES,
        redirect_uri=settings.finance_google_redirect_uri,
        autogenerate_code_verifier=False,
    )
    flow.fetch_token(code=code)
    return flow.credentials


def credentials_from_refresh_token(refresh_token: str) -> Credentials:
    return Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        scopes=GMAIL_SCOPES,
    )


def _build_service(creds: Credentials):
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _execute(request, what: str):
    """Run one Gmail request, translating failures into the typed errors."""
    try:
        return request.execute()
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        status = getattr(exc.resp, "status", None)
        if status == 401:
            raise GmailReauthRequired(f"HTTP 401 from {what}") from exc
        if status == 404:
            raise GmailNotFound(f"{what} returned 404") from exc
        raise GmailCaptureError(f"{what} failed: HTTP {status}") from exc


def _profile(service) -> dict:
    return _execute(service.users().getProfile(userId="me"), "users.getProfile")


def fetch_account_email(creds: Credentials) -> str:
    """The connected Gmail address, used only for the connection status surface."""
    profile = _profile(_build_service(creds))
    return str(profile.get("emailAddress", ""))[:320]


# --- Message normalization ----------------------------------------------------


class _TextExtractor(HTMLParser):
    """HTML to readable text: drops script/style, breaks lines at block tags."""

    _BLOCK = {
        "p", "div", "br", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer",
    }  # fmt: skip
    _SKIP = {"script", "style", "head", "title"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):  # noqa: ARG002
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self._chunks.append("\n")
        elif tag in {"td", "th"}:
            self._chunks.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in self._BLOCK:
            self._chunks.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self._chunks.append(data)

    def text(self) -> str:
        return "".join(self._chunks)


def _collapse(text: str) -> str:
    lines = (_SPACES_RE.sub(" ", line).strip() for line in text.splitlines())
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def html_to_text(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
        text = parser.text()
    except Exception:  # noqa: BLE001 - malformed markup: fall back to a crude strip
        text = re.sub(r"<[^>]+>", " ", value)
    return _collapse(unescape(text))


def _decode_part_data(data: str | None) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except (ValueError, UnicodeDecodeError):
        return ""


def payload_text(payload: dict) -> str:
    """Prefer text/plain anywhere in the MIME tree; fall back to stripped HTML."""
    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict) -> None:
        mime_type = part.get("mimeType", "")
        body = part.get("body") if isinstance(part.get("body"), dict) else {}
        if not part.get("filename"):
            if mime_type == "text/plain":
                plain.append(_decode_part_data(body.get("data")))
            elif mime_type == "text/html":
                html.append(_decode_part_data(body.get("data")))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    text = _collapse("\n".join(part for part in plain if part.strip()))
    if not text:
        text = html_to_text("\n".join(part for part in html if part.strip()))
    return text[:MAX_BODY_CHARS]


def pdf_attachments(payload: dict) -> tuple[AttachmentMeta, ...]:
    """Metadata of every PDF attachment in the MIME tree (never the bytes)."""
    found: list[AttachmentMeta] = []

    def walk(part: dict) -> None:
        body = part.get("body") if isinstance(part.get("body"), dict) else {}
        filename = part.get("filename") or ""
        mime = (part.get("mimeType") or "").lower()
        attachment_id = body.get("attachmentId")
        is_pdf = mime == "application/pdf" or filename.lower().endswith(".pdf")
        if filename and attachment_id and is_pdf:
            found.append(
                AttachmentMeta(
                    attachment_id=str(attachment_id),
                    filename=filename[:255],
                    size=int(body.get("size") or 0),
                    mime=mime or "application/pdf",
                )
            )
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    return tuple(found)


def _header(headers: list[dict], name: str) -> str:
    wanted = name.lower()
    for header in headers:
        if header.get("name", "").lower() == wanted:
            return header.get("value", "")
    return ""


def dkim_signing_domain(headers: list[dict]) -> str | None:
    """The DKIM-authenticated signing domain per Gmail's Authentication-Results.

    Only ``dkim=pass`` from Gmail's own authserv-id (``mx.google.com``) counts;
    a sender-forged extra header, a ``dkim=fail`` or a missing header yields
    ``None``. ``header.d`` wins over ``header.i`` (the signing identity).
    """
    wanted = "authentication-results"
    for header in headers:
        if header.get("name", "").lower() != wanted:
            continue
        value = header.get("value", "")
        authserv = value.split(";", 1)[0].strip().lower()
        if authserv != _TRUSTED_AUTHSERV:
            continue
        for match in _DKIM_PASS_RE.finditer(value):
            rest = match.group("rest")
            domain = _HEADER_D_RE.search(rest) or _HEADER_I_RE.search(rest)
            if domain:
                return domain.group(1).lower().strip(".")[:255]
    return None


def _received_at(message: dict, headers: list[dict]) -> datetime:
    internal = message.get("internalDate")
    if internal:
        try:
            return datetime.fromtimestamp(int(internal) / 1000, tz=UTC).replace(tzinfo=None)
        except (TypeError, ValueError, OverflowError):
            pass
    raw_date = _header(headers, "Date")
    if raw_date:
        try:
            parsed = parsedate_to_datetime(raw_date)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC).replace(tzinfo=None)
        except (TypeError, ValueError):
            pass
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_message(message: dict) -> FetchedEmail:
    payload = message.get("payload", {}) or {}
    headers = payload.get("headers", []) or []
    return FetchedEmail(
        message_id=message["id"],
        sender=_header(headers, "From")[:320],
        subject=_header(headers, "Subject")[:500],
        received_at=_received_at(message, headers),
        body_text=payload_text(payload),
        dkim_domain=dkim_signing_domain(headers),
        attachments=pdf_attachments(payload),
    )


def _fetch_message(service, message_id: str) -> FetchedEmail | None:
    try:
        message = _execute(
            service.users().messages().get(userId="me", id=message_id, format="full"),
            "messages.get",
        )
    except GmailNotFound:
        return None  # deleted between listing and reading
    return normalize_message(message)


# --- The two bounded reads ----------------------------------------------------


def _list_page(service, query: str, page_token: str | None) -> tuple[list[str], str | None]:
    response = _execute(
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=_PAGE_SIZE, pageToken=page_token),
        "messages.list",
    )
    ids = [item["id"] for item in response.get("messages", []) or [] if item.get("id")]
    return ids, response.get("nextPageToken")


def _backfill_ids(
    service, query: str, page_token: str | None, max_messages: int
) -> tuple[list[str], str | None]:
    """Up to ``max_messages`` ids from the saved page, plus the next page token."""
    ids: list[str] = []
    token = page_token
    while len(ids) < max_messages:
        page_ids, token = _list_page(service, query, token)
        ids.extend(page_ids)
        if not token:
            break
    return ids, token


def _history_added_ids(
    service, start_history_id: str, current_history: str | None, max_messages: int
) -> tuple[list[str], str | None]:
    """Added-message ids after the watermark, capped, plus the next watermark.

    A capped pass advances at a history-record boundary and returns the whole
    record, so a resumed pass never re-reads the same first ids (no livelock).
    A 404 raises ``GmailNotFound``.
    """
    ids: list[str] = []
    watermark = start_history_id
    page_token: str | None = None
    while True:
        response = _execute(
            service.users()
            .history()
            .list(
                userId="me",
                startHistoryId=start_history_id,
                historyTypes=["messageAdded"],
                maxResults=100,
                pageToken=page_token,
            ),
            "history.list",
        )
        for record in response.get("history", []) or []:
            for added in record.get("messagesAdded", []) or []:
                message_id = (added.get("message") or {}).get("id")
                if message_id and message_id not in ids:
                    ids.append(message_id)
            record_watermark = str(record.get("id", watermark))
            if len(ids) >= max_messages:
                return ids, record_watermark
            watermark = record_watermark
        page_token = response.get("nextPageToken")
        if not page_token:
            return ids, current_history or watermark


def _matching_ids(service, since: date, max_messages: int) -> set[str]:
    """Ids of the recent mailbox that satisfy the finance query (bounded pages)."""
    query = f"{after_clause(since)} {content_query()}"
    matched: set[str] = set()
    token: str | None = None
    while len(matched) < max_messages:
        page_ids, token = _list_page(service, query, token)
        matched.update(page_ids)
        if not token:
            break
    return matched


def fetch_pass(
    refresh_token: str,
    *,
    mode: str,
    query: str,
    page_token: str | None,
    history_id: str | None,
    since: date,
    known_ids: Collection[str] = (),
    max_messages: int = DEFAULT_MAX_MESSAGES,
) -> FetchResult:
    """One bounded Gmail read for ``mode`` in {"backfill", "incremental"}.

    No database access and no writes happen here, so the caller reads first and
    only then opens its write transaction (no network inside a write
    transaction). ``known_ids`` are message ids already stored as evidence; they
    are not downloaded again.
    """
    service = _build_service(credentials_from_refresh_token(refresh_token))
    current_history = str(_profile(service).get("historyId") or "") or None
    page_out: str | None = None
    backfill_done = False
    history_out = history_id or current_history

    if mode == "incremental" and history_id:
        try:
            ids, history_out = _history_added_ids(
                service, history_id, current_history, max_messages
            )
        except GmailNotFound:
            return FetchResult(
                emails=[], history_id=current_history, history_expired=True, listed=0
            )
        if ids:
            matching = _matching_ids(service, since, max_messages)
            ids = [message_id for message_id in ids if message_id in matching]
    else:
        ids, page_out = _backfill_ids(service, query, page_token, max_messages)
        backfill_done = page_out is None

    known = set(known_ids)
    emails: list[FetchedEmail] = []
    for message_id in ids:
        if message_id in known:
            continue
        email = _fetch_message(service, message_id)
        if email is not None:
            emails.append(email)
    logger.info("finance gmail fetch mode=%s listed=%d fetched=%d", mode, len(ids), len(emails))
    return FetchResult(
        emails=emails,
        page_token=page_out,
        history_id=history_out,
        backfill_done=backfill_done,
        listed=len(ids),
    )
