"""Single boundary module for the Google Calendar API (D-05).

Per Phase 8 RESEARCH.md, no other module in ``app/`` may import
``googleapiclient`` or ``google_auth_oauthlib``. The grep test in the plan's
verification step asserts this — adding ``from googleapiclient...`` anywhere
else WILL break CI.

Module exports:

  - ``GCAL_SCOPES``                read-only scope (Pitfall 4 — locked)
  - ``GCalReauthRequired``         exception that drives reauth banner UX
  - ``build_authorization_url``    Phase 1 of OAuth (auth URL with state)
  - ``exchange_code``              Phase 2 of OAuth (code → Credentials)
  - ``credentials_from_refresh_token``  rebuild Credentials from stored refresh
  - ``build_calendar_service``     googleapiclient.discovery.build wrapper
  - ``list_events_in_range``       paginated events.list with cancelled filter
  - ``list_calendars_raw``         paginated calendarList.list
  - ``is_default_selected``        D-16 default-on filter (primary or owner/writer)
  - ``normalize_event``            Pattern 7 normalization (drops cancelled)
  - ``normalize_events_response``  bulk normalize + drop-None

All-day end exclusivity: Google's ``end.date`` for all-day events is EXCLUSIVE
(a 1-day event on 2026-05-22 has ``start.date=2026-05-22, end.date=2026-05-23``).
``_parse_event_window`` returns the dates as Google delivers them; consumers
that render durations must subtract one day from ``end_dt`` for display.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config import settings

logger = logging.getLogger(__name__)


# Read-only scope. ANY ADDITION HERE TRIGGERS A CONSENT-SCREEN RE-VERIFICATION;
# PR REVIEWER MUST REJECT (Pitfall 4 — Phase 8 RESEARCH.md).
GCAL_SCOPES: list[str] = ["https://www.googleapis.com/auth/calendar.readonly"]


class GCalReauthRequired(Exception):  # noqa: N818 — public API name fixed by D-22 / RESEARCH.md Pattern 3
    """Raised when refresh fails or Google returns 401.

    Drives the reauth banner UX (D-19/D-20). Caller in service.py catches
    this and flips ``gcal_connections.status='reauth_required'``.
    """


# --- OAuth flow --------------------------------------------------------------


def _client_config() -> dict[str, Any]:
    """Inline OAuth client config — never read client_secret from disk again."""
    return {
        "web": {
            "client_id": settings.google_oauth_client_id,
            "client_secret": settings.google_oauth_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [settings.google_oauth_redirect_uri],
        }
    }


def build_authorization_url(state: str) -> str:
    """Build the Google OAuth consent URL. Caller passes our signed-JWT state.

    ``access_type='offline'`` requests a refresh token. ``prompt='consent'``
    forces the consent UI even on re-auth, which guarantees Google issues a
    new refresh token instead of silently reusing a granted one.

    PKCE is intentionally disabled (``code_verifier=""`` to short-circuit
    google_auth_oauthlib's auto-generation, then ``include_client_id=True``
    keeps the canonical web-server flow). Two ``Flow`` objects span the
    auth_url -> callback redirect, so the auto-generated verifier from
    request 1 is unrecoverable in request 2 — the upstream library raises
    ``InvalidGrantError: Missing code verifier``. We rely on the signed JWT
    state for CSRF protection (``service.make_oauth_state``) instead.
    """
    flow = Flow.from_client_config(
        _client_config(),
        scopes=GCAL_SCOPES,
        redirect_uri=settings.google_oauth_redirect_uri,
        autogenerate_code_verifier=False,
    )
    auth_url, _state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
        state=state,
    )
    return auth_url


def exchange_code(code: str) -> Credentials:
    """Exchange the OAuth code for a Credentials object (with refresh_token)."""
    flow = Flow.from_client_config(
        _client_config(),
        scopes=GCAL_SCOPES,
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    flow.fetch_token(code=code)
    return flow.credentials


def credentials_from_refresh_token(refresh_token: str) -> Credentials:
    """Reconstitute Credentials from a stored refresh token.

    Access token starts ``None``; the library mints one on first request via
    ``Credentials.refresh()`` (handled transparently by googleapiclient).
    """
    return Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
        scopes=GCAL_SCOPES,
    )


def build_calendar_service(creds: Credentials) -> Any:
    """Construct the googleapiclient Resource. cache_discovery=False suppresses
    the deprecated filesystem-cache warning in modern environments."""
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


# --- Reads -------------------------------------------------------------------


def _rfc3339(dt: datetime) -> str:
    """RFC3339 with explicit tz suffix. Pitfall 9 mitigation."""
    if dt.tzinfo is None:
        raise ValueError("datetime must be tz-aware for RFC3339 serialization")
    return dt.isoformat()


def list_events_in_range(
    service: Any,
    calendar_id: str,
    start_utc: datetime,
    end_utc: datetime,
) -> list[dict[str, Any]]:
    """Paginated events.list. Returns raw API items (cancelled NOT yet filtered).

    Catches ``RefreshError`` and re-raises as ``GCalReauthRequired``. ``HttpError``
    with HTTP 401 also re-raises as reauth-required. All other ``HttpError``
    propagates so callers can decide.
    """
    items: list[dict[str, Any]] = []
    page_token: str | None = None
    try:
        while True:
            response = (
                service.events()
                .list(
                    calendarId=calendar_id,
                    timeMin=_rfc3339(start_utc),
                    timeMax=_rfc3339(end_utc),
                    singleEvents=True,
                    orderBy="startTime",
                    maxResults=2500,
                    showDeleted=False,
                    pageToken=page_token,
                )
                .execute()
            )
            items.extend(response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break
    except RefreshError as e:
        raise GCalReauthRequired(str(e)) from e
    except HttpError as e:
        if getattr(e.resp, "status", None) == 401:
            raise GCalReauthRequired("HTTP 401 from events.list") from e
        raise
    return items


def list_calendars_raw(service: Any) -> list[dict[str, Any]]:
    """Paginated calendarList.list. minAccessRole=reader excludes freeBusyReader-only."""
    items: list[dict[str, Any]] = []
    page_token: str | None = None
    try:
        while True:
            response = (
                service.calendarList()
                .list(
                    minAccessRole="reader",
                    showHidden=False,
                    showDeleted=False,
                    pageToken=page_token,
                )
                .execute()
            )
            items.extend(response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break
    except RefreshError as e:
        raise GCalReauthRequired(str(e)) from e
    except HttpError as e:
        if getattr(e.resp, "status", None) == 401:
            raise GCalReauthRequired("HTTP 401 from calendarList.list") from e
        raise
    return items


def is_default_selected(item: dict[str, Any]) -> bool:
    """D-16: default-on = primary OR owner/writer access."""
    return bool(item.get("primary")) or item.get("accessRole") in ("owner", "writer")


# --- Normalization -----------------------------------------------------------


def _parse_event_window(
    raw: dict[str, Any],
) -> tuple[datetime | date, datetime | date, bool]:
    """Return (start_dt, end_dt, all_day) per RESEARCH.md Pattern 7."""
    start_obj = raw["start"]
    end_obj = raw["end"]
    if "dateTime" in start_obj:
        return (
            datetime.fromisoformat(start_obj["dateTime"]),
            datetime.fromisoformat(end_obj["dateTime"]),
            False,
        )
    return (
        date.fromisoformat(start_obj["date"]),
        date.fromisoformat(end_obj["date"]),
        True,
    )


def normalize_event(raw: dict[str, Any], calendar_id: str) -> dict[str, Any] | None:
    """Belt+suspenders cancelled filter (Pitfall 3) + canonical event shape.

    Returns ``None`` for cancelled events so caller can drop them via the
    ``[e for e in ... if e is not None]`` idiom.
    """
    if raw.get("status") == "cancelled":
        return None
    start_dt, end_dt, all_day = _parse_event_window(raw)
    return {
        "id": raw["id"],
        "calendar_id": calendar_id,
        "summary": raw.get("summary", "(no title)"),
        "start_dt": start_dt,
        "end_dt": end_dt,
        "all_day": all_day,
        "status": raw.get("status", "confirmed"),
    }


def normalize_events_response(
    items: list[dict[str, Any]], calendar_id: str
) -> list[dict[str, Any]]:
    """Apply ``normalize_event`` and drop ``None`` (cancelled) entries."""
    out: list[dict[str, Any]] = []
    for raw in items:
        ev = normalize_event(raw, calendar_id)
        if ev is not None:
            out.append(ev)
    return out
