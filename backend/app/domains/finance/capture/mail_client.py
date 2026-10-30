"""The one Google Gmail boundary for capture (ADR-0055).

No other module in ``app/`` may import ``googleapiclient``/``google_auth_oauthlib``
for capture; the Calendar boundary is the separate ``domains/gcal/client.py``.
This module owns the OAuth helpers for the *separate finance connection* (same
OAuth client, only ``gmail.readonly``), the label/filter contract, and the
watermark-based incremental read. It is deliberately dumb: it returns
normalized emails, never touches the database, and raises typed errors for the
service layer to translate into the connection lifecycle.

Transport is polling via ``users.history.list`` from the stored history id; a
404 (expired history) falls back to a capped label listing and a new watermark.
The sync never asks Gmail for anything outside the owner's finance label.
"""

from __future__ import annotations

import base64
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import settings

logger = logging.getLogger(__name__)

GMAIL_SCOPES: list[str] = ["https://www.googleapis.com/auth/gmail.readonly"]

# One sync pass reads at most this many messages; the next pass continues from
# the same watermark. The owner's mailbox volume is tiny, so this is a paranoia
# cap, not a throughput control (ADR-0055: capped, never blocks a request).
DEFAULT_MAX_MESSAGES = 20

# A raw alert body is capped before encryption: enough for parsing, far below
# "store the mailbox". The cap is applied before storage, never by the parser.
MAX_BODY_CHARS = 32_000

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


class GmailCaptureError(Exception):
    """A non-auth failure while reading Gmail (transport, malformed, label)."""


class GmailReauthRequired(Exception):  # noqa: N818 — mirrors the gcal seam name
    """Refresh failed or Gmail returned 401; the connection needs re-consent."""


class GmailLabelMissingError(GmailCaptureError):
    """The owner's finance label does not exist in the mailbox."""


@dataclass(frozen=True)
class FetchedEmail:
    """One normalized transaction-alert email (no database identity yet)."""

    message_id: str
    sender: str
    subject: str
    received_at: datetime  # naive UTC, the schema's timestamp convention
    body_text: str


@dataclass(frozen=True)
class FetchResult:
    """The emails of one sync pass plus the watermark the next pass starts at."""

    emails: list[FetchedEmail]
    watermark: str | None
    full_resync: bool = False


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


# --- Message helpers ----------------------------------------------------------


def _decode_part_data(data: str | None) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except (ValueError, UnicodeDecodeError):
        return ""


def _strip_html(value: str) -> str:
    text = _HTML_TAG_RE.sub(" ", value)
    text = _WHITESPACE_RE.sub(" ", text)
    return _BLANK_LINES_RE.sub("\n\n", text).strip()


def _payload_text(payload: dict) -> str:
    """Prefer text/plain anywhere in the MIME tree; fall back to stripped HTML."""
    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict) -> None:
        mime_type = part.get("mimeType", "")
        body = part.get("body", {}) if isinstance(part.get("body"), dict) else {}
        if mime_type == "text/plain":
            plain.append(_decode_part_data(body.get("data")))
        elif mime_type == "text/html":
            html.append(_decode_part_data(body.get("data")))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    text = "\n".join(part for part in plain if part.strip())
    if not text:
        text = _strip_html("\n".join(part for part in html if part.strip()))
    compact = "\n".join(line.strip() for line in text.splitlines())
    compact = _BLANK_LINES_RE.sub("\n\n", compact).strip()
    return compact[:MAX_BODY_CHARS]


def _header(headers: list[dict], name: str) -> str:
    wanted = name.lower()
    for header in headers:
        if header.get("name", "").lower() == wanted:
            return header.get("value", "")
    return ""


def _received_at(message: dict, headers: list[dict]) -> datetime:
    internal = message.get("internalDate")
    if internal:
        try:
            return datetime.fromtimestamp(int(internal) / 1000, tz=UTC).replace(tzinfo=None)
        except (TypeError, ValueError):
            pass
    raw_date = _header(headers, "Date")
    if raw_date:
        try:
            from email.utils import parsedate_to_datetime

            parsed = parsedate_to_datetime(raw_date)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC).replace(tzinfo=None)
        except (TypeError, ValueError):
            pass
    return datetime.now(UTC).replace(tzinfo=None)


def _resolve_label_id(service, label: str) -> str:
    """Find the owner's finance label by name; missing label is a setup error."""
    wanted = label.strip().lower()
    try:
        response = service.users().labels().list(userId="me").execute()
    except RefreshError as exc:  # pragma: no cover - exercised through the service
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        if getattr(exc.resp, "status", None) == 401:
            raise GmailReauthRequired("HTTP 401 from labels.list") from exc
        raise GmailCaptureError(f"labels.list failed: {exc}") from exc
    for item in response.get("labels", []) or []:
        if item.get("name", "").strip().lower() == wanted:
            return item["id"]
    raise GmailLabelMissingError(
        f"Gmail label '{label}' was not found. Create a filter/label for transaction "
        "alerts, then run the sync again."
    )


def _fetch_message(service, message_id: str, label_id: str) -> FetchedEmail | None:
    try:
        message = (
            service.users().messages().get(userId="me", id=message_id, format="full").execute()
        )
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        if getattr(exc.resp, "status", None) == 401:
            raise GmailReauthRequired("HTTP 401 from messages.get") from exc
        raise GmailCaptureError(f"messages.get failed: {exc}") from exc

    label_ids = message.get("labelIds") or []
    if label_id not in label_ids:
        # The message no longer carries the finance label (moved/archived away):
        # the label is the contract, so it is not capture material any more.
        return None
    payload = message.get("payload", {})
    headers = payload.get("headers", []) or []
    return FetchedEmail(
        message_id=message.get("id", message_id),
        sender=_header(headers, "From")[:320],
        subject=_header(headers, "Subject")[:500],
        received_at=_received_at(message, headers),
        body_text=_payload_text(payload),
    )


def _message_ids_from_history(
    service,
    start_history_id: str,
    current_history_id: str | None,
    label_id: str,
    max_messages: int,
) -> tuple[list[str], str | None, bool]:
    """Collect added-message ids after the watermark, capped.

    Returns ``(ids, next_watermark, hit_cap)``. The watermark advances to the
    last history record we consumed, so a capped pass resumes rather than
    skipping, and a completed pass advances to the profile's current id.
    """
    ids: list[str] = []
    watermark = start_history_id
    page_token: str | None = None
    try:
        while True:
            response = (
                service.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=start_history_id,
                    historyTypes=["messageAdded"],
                    maxResults=100,
                    pageToken=page_token,
                )
                .execute()
            )
            for record in response.get("history", []) or []:
                for added in record.get("messagesAdded", []) or []:
                    message = added.get("message", {})
                    message_id = message.get("id")
                    if (
                        message_id
                        and label_id in (message.get("labelIds") or [])
                        and message_id not in ids
                    ):
                        ids.append(message_id)
                record_watermark = str(record.get("id", watermark))
                if len(ids) >= max_messages:
                    # Advance at the record boundary and return the whole record:
                    # trimming to the cap while keeping the old watermark would
                    # re-read the same first ids forever (a capped-pass livelock).
                    # The caller fetches every returned id, so each message is
                    # ingested exactly once across passes.
                    return ids, record_watermark, True
                watermark = record_watermark
            page_token = response.get("nextPageToken")
            if not page_token:
                return ids, current_history_id or watermark, False
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        status = getattr(exc.resp, "status", None)
        if status == 401:
            raise GmailReauthRequired("HTTP 401 from history.list") from exc
        if status == 404:
            # History expired (Gmail keeps it ~a week): re-seed from the label.
            return [], current_history_id, True
        raise GmailCaptureError(f"history.list failed: {exc}") from exc


def _list_label_message_ids(service, label_id: str, max_messages: int) -> list[str]:
    try:
        response = (
            service.users()
            .messages()
            .list(userId="me", labelIds=[label_id], maxResults=max_messages)
            .execute()
        )
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        if getattr(exc.resp, "status", None) == 401:
            raise GmailReauthRequired("HTTP 401 from messages.list") from exc
        raise GmailCaptureError(f"messages.list failed: {exc}") from exc
    return [item["id"] for item in response.get("messages", []) or [] if item.get("id")]


def fetch_account_email(creds: Credentials) -> str:
    """The connected Gmail address, used only for the connection status surface."""
    service = _build_service(creds)
    try:
        profile = service.users().getProfile(userId="me").execute()
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        if getattr(exc.resp, "status", None) == 401:
            raise GmailReauthRequired("HTTP 401 from users.getProfile") from exc
        raise GmailCaptureError(f"users.getProfile failed: {exc}") from exc
    return str(profile.get("emailAddress", ""))[:320]


# --- The one sync read --------------------------------------------------------


def fetch_new_emails(
    refresh_token: str,
    label: str,
    start_history_id: str | None,
    *,
    max_messages: int = DEFAULT_MAX_MESSAGES,
) -> FetchResult:
    """One capped, watermark-driven Gmail read. Blocking; call via a thread.

    No database access and no writes happen here, so the caller can fetch first
    and only then open a write transaction (ADR-0055: no network inside the
    SQLite writer).
    """
    creds = credentials_from_refresh_token(refresh_token)
    service = _build_service(creds)
    try:
        profile = service.users().getProfile(userId="me").execute()
    except RefreshError as exc:
        raise GmailReauthRequired(str(exc)) from exc
    except HttpError as exc:
        if getattr(exc.resp, "status", None) == 401:
            raise GmailReauthRequired("HTTP 401 from users.getProfile") from exc
        raise GmailCaptureError(f"users.getProfile failed: {exc}") from exc
    current_history = str(profile.get("historyId") or "") or None
    label_id = _resolve_label_id(service, label)

    full_resync = start_history_id is None
    watermark = current_history
    ids: list[str] = []
    if start_history_id:
        ids, watermark, hit_cap = _message_ids_from_history(
            service, start_history_id, current_history, label_id, max_messages
        )
        if hit_cap and not ids:
            full_resync = True
    if full_resync:
        # v1 limitation: a first/reseed listing with more than one capped page
        # cannot be paged with a Gmail history cursor, so the oldest page is
        # re-read until the queue fits one cap; the owner's alert volume is
        # small. Recorded in the finance README as a follow-up.
        ids = _list_label_message_ids(service, label_id, max_messages)
        watermark = current_history

    emails: list[FetchedEmail] = []
    # ``ids`` may exceed one cap when a single history record is larger than it;
    # that record is fetched whole so the watermark can advance past it.
    for message_id in ids:
        email = _fetch_message(service, message_id, label_id)
        if email is not None:
            emails.append(email)
    logger.info(
        "finance gmail fetch label=%s full_resync=%s messages=%d",
        label,
        full_resync,
        len(emails),
    )
    return FetchResult(emails=emails, watermark=watermark, full_resync=full_resync)
