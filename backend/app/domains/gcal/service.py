"""Public domain boundary for Google Calendar (D-22).

This module is the ONLY entry point other domains may use to read GCal data.
``client.py`` is the underlying Google API boundary; this module wraps it with
DB persistence, status lifecycle, and the OAuth state JWT helpers.

Public surface (per D-22):

  - ``connect(db, user_id, code)``               OAuth callback handler
  - ``disconnect(db, user_id)``                  delete connection + calendars
  - ``list_calendars(db, user_id)``              picker rows
  - ``set_selected_calendars(db, user_id, ids)``
  - ``list_events_for_day(db, user_id, d)``      read-through; flips status on
                                                 RefreshError
  - ``get_connection_status(db, user_id)``       drives banners
  - ``ping_all_connections(db)``                 daily APScheduler job target

Plus the OAuth state CSRF helpers ``make_oauth_state`` / ``verify_oauth_state``
(RESEARCH Pattern 6 — short-lived JWT instead of a stateful row).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds, today
from app.domains.gcal import client as gcal_client
from app.domains.gcal.crypto import decrypt_refresh_token, encrypt_refresh_token
from app.domains.gcal.models import GCalCalendar, GCalConnection

logger = logging.getLogger(__name__)


OAUTH_STATE_TTL = timedelta(minutes=5)
_OAUTH_STATE_PURPOSE = "gcal_oauth_state"


# --- OAuth state (CSRF) ------------------------------------------------------


def make_oauth_state(user_id: str) -> str:
    """Sign a short-lived state JWT carrying the user_id and a purpose claim."""
    payload = {
        "sub": user_id,
        "purpose": _OAUTH_STATE_PURPOSE,
        "exp": datetime.now(UTC) + OAUTH_STATE_TTL,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def verify_oauth_state(state: str) -> str:
    """Validate the state JWT and return the user_id.

    Raises ``ValueError`` on bad signature, expired token, or wrong purpose
    claim. ``ValueError`` (not ``HTTPException``) so router can translate to
    the right redirect.
    """
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise ValueError(f"invalid oauth state: {e}") from e
    if payload.get("purpose") != _OAUTH_STATE_PURPOSE:
        raise ValueError("oauth state purpose mismatch")
    sub = payload.get("sub")
    if not isinstance(sub, str):
        raise ValueError("oauth state missing sub")
    return sub


# --- Helpers ----------------------------------------------------------------


async def _get_connection(db: AsyncSession, user_id: str) -> GCalConnection | None:
    result = await db.execute(select(GCalConnection).where(GCalConnection.user_id == user_id))
    return result.scalar_one_or_none()


async def _flip_to_reauth_required(db: AsyncSession, user_id: str, reason: str) -> None:
    """Flip status -> reauth_required and persist a truncated reason.

    The reason is logged through TokenScrubFilter; truncating to 240 chars
    keeps it well within the 255 column width and protects against pathological
    upstream messages.
    """
    truncated = (reason or "")[:240]
    await db.execute(
        update(GCalConnection)
        .where(GCalConnection.user_id == user_id)
        .values(status="reauth_required", last_error=truncated)
    )
    await db.flush()
    logger.warning("GCal reauth_required user=%s", user_id)


# --- D-22 public boundary ---------------------------------------------------


async def connect(db: AsyncSession, user_id: str, code: str) -> GCalConnection:
    """Exchange OAuth code → encrypted refresh token row + calendar list.

    Per D-16, calendars are persisted with ``selected = is_default_selected(...)``
    (primary OR owner/writer access). ``last_refreshed_at`` is set to ``now_utc``
    on connect since the code exchange just minted a fresh access token (the
    Plan 03 deploy smoke check relies on this being non-NULL).
    """
    creds = gcal_client.exchange_code(code)
    refresh_token = creds.refresh_token
    if not refresh_token:
        raise ValueError("Google did not return a refresh_token")

    encrypted = encrypt_refresh_token(refresh_token)
    now_utc = datetime.now(UTC).replace(tzinfo=None)

    # Upsert: the UQ on user_id makes this a delete-then-insert.
    await db.execute(delete(GCalConnection).where(GCalConnection.user_id == user_id))
    await db.execute(delete(GCalCalendar).where(GCalCalendar.user_id == user_id))

    # Discover identity + calendar list using the freshly-issued credentials.
    service = gcal_client.build_calendar_service(creds)
    raw_calendars = gcal_client.list_calendars_raw(service)
    primary_email = _email_from_calendars(raw_calendars)

    conn = GCalConnection(
        user_id=user_id,
        email=primary_email or "",
        refresh_token_encrypted=encrypted,
        status="active",
        connected_at=now_utc,
        last_refreshed_at=now_utc,
    )
    db.add(conn)

    for raw in raw_calendars:
        cal = GCalCalendar(
            user_id=user_id,
            google_calendar_id=raw["id"],
            summary=raw.get("summary", raw.get("id", "")),
            access_role=raw.get("accessRole", "reader"),
            is_primary=bool(raw.get("primary", False)),
            background_color=raw.get("backgroundColor"),
            selected=gcal_client.is_default_selected(raw),
        )
        db.add(cal)

    await db.flush()
    write_effect(EffectResource.gcal)
    logger.info(
        "GCal connect user=%s email=%s calendars=%d",
        user_id,
        primary_email,
        len(raw_calendars),
    )
    return conn


def _email_from_calendars(raw: list[dict]) -> str | None:
    """The primary calendar's id is the user's Google account email."""
    for item in raw:
        if item.get("primary"):
            return item.get("id")
    return None


async def disconnect(db: AsyncSession, user_id: str) -> None:
    """Delete this user's gcal_calendars and gcal_connections rows."""
    await db.execute(delete(GCalCalendar).where(GCalCalendar.user_id == user_id))
    await db.execute(delete(GCalConnection).where(GCalConnection.user_id == user_id))
    await db.flush()
    write_effect(EffectResource.gcal)
    logger.info("gcal_disconnect user=%s", user_id)


async def list_calendars(db: AsyncSession, user_id: str) -> list[GCalCalendar]:
    """Settings picker rows. Primary first, then alphabetical by summary."""
    result = await db.execute(
        select(GCalCalendar)
        .where(GCalCalendar.user_id == user_id)
        .order_by(GCalCalendar.is_primary.desc(), GCalCalendar.summary.asc())
    )
    return list(result.scalars().all())


async def set_selected_calendars(db: AsyncSession, user_id: str, calendar_ids: list[str]) -> None:
    """Toggle ``selected`` on the user's gcal_calendars rows.

    Rows whose ``google_calendar_id`` IS in ``calendar_ids`` become selected;
    rows NOT in the list become unselected. Executed as two UPDATEs for clarity.
    """
    if calendar_ids:
        await db.execute(
            update(GCalCalendar)
            .where(
                GCalCalendar.user_id == user_id,
                GCalCalendar.google_calendar_id.in_(calendar_ids),
            )
            .values(selected=True)
        )
        await db.execute(
            update(GCalCalendar)
            .where(
                GCalCalendar.user_id == user_id,
                GCalCalendar.google_calendar_id.not_in(calendar_ids),
            )
            .values(selected=False)
        )
    else:
        await db.execute(
            update(GCalCalendar).where(GCalCalendar.user_id == user_id).values(selected=False)
        )
    await db.flush()
    write_effect(EffectResource.gcal)


async def list_events_for_day(db: AsyncSession, user_id: str, d: date) -> list[dict]:
    """Read-through events.list per RESEARCH Pattern 3.

    Returns ``[]`` (NOT raising) when the connection is missing or in any
    state other than ``active``. Empty list != reauth_required (D-21) — only
    a caught ``GCalReauthRequired`` flips status.
    """
    conn = await _get_connection(db, user_id)
    if conn is None or conn.status != "active":
        return []

    selected_result = await db.execute(
        select(GCalCalendar).where(
            GCalCalendar.user_id == user_id,
            GCalCalendar.selected.is_(True),
        )
    )
    selected = list(selected_result.scalars().all())
    if not selected:
        return []

    start_utc, end_utc = await day_bounds(db, user_id, d)
    refresh_token = decrypt_refresh_token(conn.refresh_token_encrypted)
    creds = gcal_client.credentials_from_refresh_token(refresh_token)
    service = gcal_client.build_calendar_service(creds)

    merged: list[dict] = []
    try:
        for cal in selected:
            raw_items = gcal_client.list_events_in_range(
                service, cal.google_calendar_id, start_utc, end_utc
            )
            merged.extend(gcal_client.normalize_events_response(raw_items, cal.google_calendar_id))
    except gcal_client.GCalReauthRequired as e:
        await _flip_to_reauth_required(db, user_id, str(e))
        return []
    return merged


async def get_connection_status(db: AsyncSession, user_id: str) -> dict:
    """Return GCalConnectionStatus-shaped dict; ``disconnected`` if no row."""
    conn = await _get_connection(db, user_id)
    if conn is None:
        return {
            "status": "disconnected",
            "email": None,
            "connected_at": None,
            "last_pinged_at": None,
        }
    return {
        "status": conn.status,
        "email": conn.email,
        "connected_at": conn.connected_at,
        "last_pinged_at": conn.last_pinged_at,
    }


async def ping_all_connections(db: AsyncSession) -> None:
    """APScheduler entry point — once-per-day token-health check.

    Calls ``list_events_for_day`` for each active connection (which catches
    ``GCalReauthRequired`` and flips status). Always updates ``last_pinged_at``.
    """
    result = await db.execute(select(GCalConnection).where(GCalConnection.status == "active"))
    conns = list(result.scalars().all())
    now_utc_naive = datetime.now(UTC).replace(tzinfo=None)
    for conn in conns:
        try:
            await list_events_for_day(db, conn.user_id, await today(db, conn.user_id))
        except Exception:
            logger.exception("GCal ping failed user=%s", conn.user_id)
        # Always stamp last_pinged_at — pinged means "we tried today".
        await db.execute(
            update(GCalConnection)
            .where(GCalConnection.user_id == conn.user_id)
            .values(last_pinged_at=now_utc_naive)
        )
    await db.flush()
