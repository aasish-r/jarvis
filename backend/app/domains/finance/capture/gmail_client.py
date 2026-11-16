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

Plus one on-demand read for the holdings import (#359): ``fetch_attachment``
returns a CAS PDF's bytes, which the caller decrypts in memory and never stores.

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
from email.utils import parseaddr, parsedate_to_datetime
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
_RESINFO_DKIM_PASS_RE = re.compile(r"^dkim\s*=\s*pass\b", re.IGNORECASE)
_CHARSET_RE = re.compile(r"charset\s*=\s*\"?([A-Za-z0-9_\-:.]+)", re.IGNORECASE)
# Only Gmail's own verdict counts, and only from the topmost header (Gmail
# prepends its own; anything below it was supplied by the sender).
_TRUSTED_AUTHSERV = "mx.google.com"
# Token errors that mean "the grant is gone"; anything else is transient.
_FATAL_REFRESH_ERRORS = ("invalid_grant", "unauthorized_client", "invalid_client")
# A text/plain part shorter than this next to a much larger HTML part is a stub.
_PLAIN_STUB_CHARS = 200


class GmailCaptureError(Exception):
    """A non-auth failure while reading Gmail (transport, malformed)."""


class GmailReauthRequired(Exception):  # noqa: N818 - mirrors the gcal seam name
    """Refresh failed or Gmail returned 401; the connection needs re-consent."""


class GmailInvalidPageTokenError(GmailCaptureError):
    """Gmail rejected a saved ``messages.list`` page token (HTTP 400)."""


class GmailNotFound(GmailCaptureError):  # noqa: N818 - a signal, not a failure
    """Gmail answered 404: an expired history id, or a message deleted mid-read."""


@dataclass(frozen=True)
class AttachmentMeta:
    """PDF attachment metadata only; the bytes are fetched on demand later."""

    attachment_id: str
    filename: str
    size: int
    mime: str
    part_id: str = ""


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
    history_drained: bool = False
    listed: int = 0
    failed_ids: tuple[str, ...] = ()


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


def _execute(request, what: str, *, page_token: str | None = None):
    """Run one Gmail request, translating failures into the typed errors."""
    try:
        return request.execute()
    except RefreshError as exc:
        text = str(exc).lower()
        if any(code in text for code in _FATAL_REFRESH_ERRORS):
            raise GmailReauthRequired(str(exc)) from exc
        raise GmailCaptureError(f"{what} token refresh failed (transient)") from exc
    except HttpError as exc:
        status = getattr(exc.resp, "status", None)
        if status == 401:
            raise GmailReauthRequired(f"HTTP 401 from {what}") from exc
        if status == 400 and page_token:
            raise GmailInvalidPageTokenError(f"{what} rejected the page token") from exc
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
        if tag == "body":
            # An omitted </head> must not swallow the whole document.
            self._skip_depth = 0
        elif tag in self._SKIP:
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


def _part_charset(part: dict) -> str:
    for header in part.get("headers", []) or []:
        if header.get("name", "").lower() == "content-type":
            match = _CHARSET_RE.search(header.get("value", ""))
            if match:
                return match.group(1)
    return "utf-8"


def _decode_part_data(data: str | None, charset: str = "utf-8") -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return ""
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def payload_text(payload: dict) -> str:
    """Prefer text/plain anywhere in the MIME tree; fall back to stripped HTML.

    A tiny text/plain stub ("view this email in your browser") next to a real
    HTML body loses to the HTML. Parts decode with their declared charset.
    """
    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict) -> None:
        mime_type = part.get("mimeType", "")
        body = part.get("body") if isinstance(part.get("body"), dict) else {}
        if not part.get("filename"):
            if mime_type == "text/plain":
                plain.append(_decode_part_data(body.get("data"), _part_charset(part)))
            elif mime_type == "text/html":
                html.append(_decode_part_data(body.get("data"), _part_charset(part)))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    text = _collapse("\n".join(part for part in plain if part.strip()))
    html_text = html_to_text("\n".join(part for part in html if part.strip())) if html else ""
    if not text or (len(text) < _PLAIN_STUB_CHARS and len(html_text) > 4 * len(text)):
        text = html_text or text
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
                    part_id=str(part.get("partId") or ""),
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


def _strip_comments_and_quotes(value: str) -> str:
    """Drop RFC 8601 ``(comments)`` (nested) and ``"quoted strings"``.

    Sender-controlled text (a MAIL FROM local part inside Gmail's spf comment)
    can contain ``dkim=pass header.d=...``; it must never be parsed as a result.
    """
    out: list[str] = []
    depth = 0
    in_quote = False
    escaped = False
    for char in value:
        if escaped:
            escaped = False
            continue
        if char == "\\" and (in_quote or depth):
            escaped = True
            continue
        if in_quote:
            if char == '"':
                in_quote = False
            continue
        if char == '"' and not depth:
            in_quote = True
            out.append(" ")
        elif char == "(":
            depth += 1
            out.append(" ")
        elif char == ")" and depth:
            depth -= 1
        elif not depth:
            out.append(char)
    return "".join(out)


def _domain_of(address: str) -> str:
    return parseaddr(address)[1].rpartition("@")[2].lower().strip(".")


def _aligned(signing: str, from_domain: str) -> bool:
    if not from_domain:
        return False
    return (
        signing == from_domain
        or signing.endswith("." + from_domain)
        or from_domain.endswith("." + signing)
    )


def dkim_signing_domain(headers: list[dict]) -> str | None:
    """The DKIM-authenticated signing domain per Gmail's Authentication-Results.

    Only the TOPMOST ``Authentication-Results`` header is read (Gmail prepends
    its own; lower ones are sender-supplied) and only when its authserv-id is
    ``mx.google.com``; if it is not, or it has no ``dkim=pass``, the answer is
    ``None`` whatever sits further down. Comments and quoted strings are
    stripped and results split on ``;`` so injected text cannot count. With
    several passes the one aligned with the From domain wins (an ESP signature
    must not outrank the bank's), else the first.
    """
    top = next((h for h in headers if h.get("name", "").lower() == "authentication-results"), None)
    if top is None:
        return None
    parts = _strip_comments_and_quotes(top.get("value", "")).split(";")
    authserv = parts[0].split()[0].lower() if parts[0].split() else ""
    if authserv != _TRUSTED_AUTHSERV:
        return None
    candidates: list[str] = []
    for resinfo in parts[1:]:
        resinfo = resinfo.strip()
        if not resinfo.lower().startswith("dkim"):
            # Gmail lists every dkim result before spf/dmarc; anything after the
            # first non-dkim method is where sender-controlled text can sit.
            break
        if not _RESINFO_DKIM_PASS_RE.match(resinfo):
            continue
        props: dict[str, str] = {}
        for token in resinfo.split()[1:]:
            key, _, val = token.partition("=")
            props.setdefault(key.lower(), val)
        domain = props.get("header.d") or props.get("header.i", "").rpartition("@")[2]
        domain = (domain or "").lower().strip(".")
        if domain and re.fullmatch(r"[a-z0-9.\-]+", domain):
            candidates.append(domain[:255])
    if not candidates:
        return None
    from_domain = _domain_of(_header(headers, "From"))
    for domain in candidates:
        if _aligned(domain, from_domain):
            return domain
    return candidates[0]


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


# --- Attachment bytes on demand (#359) ----------------------------------------

# A CAS PDF is far below this; anything larger is not a statement worth opening.
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024


def _find_part(payload: dict, part_id: str) -> dict | None:
    if str(payload.get("partId") or "") == part_id:
        return payload
    for child in payload.get("parts", []) or []:
        found = _find_part(child, part_id)
        if found is not None:
            return found
    return None


def _attachment_data(service, message_id: str, attachment_id: str) -> str:
    response = _execute(
        service.users()
        .messages()
        .attachments()
        .get(userId="me", messageId=message_id, id=attachment_id),
        "attachments.get",
    )
    return str(response.get("data") or "")


def fetch_attachment(
    refresh_token: str, message_id: str, attachment_id: str, *, part_id: str = ""
) -> bytes:
    """One attachment's bytes, decoded; never stored, never logged.

    Gmail attachment ids are not stable across message reads, so when the stored
    id is refused (400/404) the message is re-read and the part found again by
    its ``part_id``. No database access happens here (the caller holds no write
    transaction). Blocking; call via a thread.
    """
    service = _build_service(credentials_from_refresh_token(refresh_token))
    try:
        data = _attachment_data(service, message_id, attachment_id)
    except GmailCaptureError as exc:
        if not part_id:
            raise
        message = _execute(
            service.users().messages().get(userId="me", id=message_id, format="full"),
            "messages.get",
        )
        part = _find_part(message.get("payload", {}) or {}, part_id)
        fresh = ((part or {}).get("body") or {}).get("attachmentId")
        if not fresh:
            raise GmailNotFound("attachment part is gone") from exc
        data = _attachment_data(service, message_id, str(fresh))
    if len(data) > MAX_ATTACHMENT_BYTES * 4 // 3 + 4:
        raise GmailCaptureError("attachment too large")
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise GmailCaptureError("attachment data is not base64") from exc


# --- The two bounded reads ----------------------------------------------------


def _list_page(service, query: str, page_token: str | None) -> tuple[list[str], str | None]:
    response = _execute(
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=_PAGE_SIZE, pageToken=page_token),
        "messages.list",
        page_token=page_token,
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
        try:
            page_ids, token = _list_page(service, query, token)
        except GmailInvalidPageTokenError:
            # A rejected saved token must not wedge the backfill: restart from
            # the newest page (stored ids are skipped, so this is cheap).
            logger.warning("finance gmail page token rejected; restarting the listing")
            ids, token = [], None
            continue
        ids.extend(page_ids)
        if not token:
            break
    return ids, token


def _history_added_ids(
    service, start_history_id: str, current_history: str | None, max_messages: int
) -> tuple[list[str], str | None, bool]:
    """Added-message ids after the watermark, capped, plus the next watermark.

    The third value is ``True`` only when the history was read to its end.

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
                return ids, record_watermark, False
            watermark = record_watermark
        page_token = response.get("nextPageToken")
        if not page_token:
            return ids, current_history or watermark, True


_MAX_MATCH_PAGES = 100


def _matching_ids(service, since: date) -> set[str]:
    """Every id in the mailbox since ``since`` that satisfies the finance query.

    Paged until exhausted (a capped listing could hide a history add and lose
    it for good); bounded by the date window and a page ceiling.
    """
    query = f"{after_clause(since)} {content_query()}"
    matched: set[str] = set()
    token: str | None = None
    for _ in range(_MAX_MATCH_PAGES):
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
    drained = False

    if mode == "incremental" and history_id:
        try:
            ids, history_out, drained = _history_added_ids(
                service, history_id, current_history, max_messages
            )
        except GmailNotFound:
            return FetchResult(
                emails=[], history_id=current_history, history_expired=True, listed=0
            )
        if ids:
            matching = _matching_ids(service, since)
            ids = [message_id for message_id in ids if message_id in matching]
    else:
        ids, page_out = _backfill_ids(service, query, page_token, max_messages)
        backfill_done = page_out is None

    known = set(known_ids)
    emails: list[FetchedEmail] = []
    failed: list[str] = []
    for message_id in ids:
        if message_id in known:
            continue
        try:
            email = _fetch_message(service, message_id)
        except GmailCaptureError:
            # One flaky message must not discard the pass; the service retries
            # it next pass (bounded) while keeping every message that did load.
            failed.append(message_id)
            continue
        if email is not None:
            emails.append(email)
    logger.info(
        "finance gmail fetch mode=%s listed=%d fetched=%d failed=%d",
        mode,
        len(ids),
        len(emails),
        len(failed),
    )
    return FetchResult(
        emails=emails,
        page_token=page_out,
        history_id=history_out,
        backfill_done=backfill_done,
        history_drained=drained,
        listed=len(ids),
        failed_ids=tuple(failed),
    )
