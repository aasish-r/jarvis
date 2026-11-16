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
  - ``sync_busy_for_user(db, user_id)``          refresh the cached busy rollup
  - ``sync_all_connections(db)``                 scheduled cache-refresh target
  - ``read_busy_for_day(db, user_id, d)``        cache-only busy/free read for
                                                 the coach (no live Google call)
  - ``purge_expired_busy_cache(db, user_id, d)`` retention for one user
  - ``get_connection_status(db, user_id)``       drives banners
  - ``ping_all_connections(db)``                 daily APScheduler job target

The busy rollup (#169) is the cache the coach reads instead of paying a live
``events.list`` per question: per-local-day busy intervals with source identity
and no calendar content, replaced on each sync, silently degrading to a status
of ``unknown``/``stale`` rather than ever claiming "free".

Plus the OAuth state CSRF helpers ``make_oauth_state`` / ``verify_oauth_state``
(RESEARCH Pattern 6 — short-lived JWT instead of a stateful row).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.core.time import day_bounds, today, user_tz
from app.domains.gcal import busy
from app.domains.gcal import client as gcal_client
from app.domains.gcal.crypto import decrypt_refresh_token, encrypt_refresh_token
from app.domains.gcal.models import (
    GCalBusyDay,
    GCalBusyInterval,
    GCalCalendar,
    GCalConnection,
)

logger = logging.getLogger(__name__)


OAUTH_STATE_TTL = timedelta(minutes=5)
_OAUTH_STATE_PURPOSE = "gcal_oauth_state"


# --- OAuth state (CSRF) ------------------------------------------------------


def make_oauth_state(user_id: str) -> str:
    """Sign a short-lived state JWT carrying the user_id and a purpose claim."""
    payload = {
        "sub": user_id,
        "purpose": _OAUTH_STATE_PURPOSE,
        "aud": _OAUTH_STATE_PURPOSE,  # keeps the state from doubling as a bearer token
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
        payload = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=_OAUTH_STATE_PURPOSE,
        )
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


async def _clear_busy_cache(db: AsyncSession, user_id: str) -> None:
    """Delete this user's cached busy rollup rows.

    Called whenever the cache's premise changes — connect, disconnect, or a
    calendar-selection change — so a reader never sees rows derived from state
    that no longer applies. The next scheduled sync repopulates the window.
    """
    await db.execute(delete(GCalBusyInterval).where(GCalBusyInterval.user_id == user_id))
    await db.execute(delete(GCalBusyDay).where(GCalBusyDay.user_id == user_id))


def _truncate_error(reason: str) -> str:
    """Keep an upstream error inside the 255-char column (and scrubber-logged)."""
    return (reason or "")[:240]


def _record_sync_failure(conn: GCalConnection, reason: str) -> None:
    """Persist the last cache-sync failure without touching the last success.

    ``cache_synced_at`` staying put is what makes the old cache degrade to
    ``stale`` instead of silently reading as fresh; a later success clears it.
    """
    conn.cache_sync_error = _truncate_error(reason)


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

    # Upsert: the UQ on user_id makes this a delete-then-insert. The busy cache
    # was derived from the previous connection/calendar set, so it goes too.
    await db.execute(delete(GCalConnection).where(GCalConnection.user_id == user_id))
    await db.execute(delete(GCalCalendar).where(GCalCalendar.user_id == user_id))
    await _clear_busy_cache(db, user_id)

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
    """Delete this user's gcal_calendars, gcal_connections, and busy cache rows."""
    await db.execute(delete(GCalCalendar).where(GCalCalendar.user_id == user_id))
    await db.execute(delete(GCalConnection).where(GCalConnection.user_id == user_id))
    await _clear_busy_cache(db, user_id)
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
    # The cached rollup was built from the old selected set; drop it so a read
    # cannot mix calendars the user just deselected into "busy".
    await _clear_busy_cache(db, user_id)
    await db.execute(
        update(GCalConnection).where(GCalConnection.user_id == user_id).values(cache_synced_at=None)
    )
    await db.flush()
    write_effect(EffectResource.gcal)


async def _selected_calendars(db: AsyncSession, user_id: str) -> list[GCalCalendar]:
    result = await db.execute(
        select(GCalCalendar).where(
            GCalCalendar.user_id == user_id,
            GCalCalendar.selected.is_(True),
        )
    )
    return list(result.scalars().all())


def _fetch_normalized_events(
    conn: GCalConnection,
    selected: list[GCalCalendar],
    start_utc: datetime,
    end_utc: datetime,
) -> list[dict]:
    """Blocking Google read across the selected calendars (D-05 boundary).

    Raises ``GCalReauthRequired``; the caller owns the status flip so the
    read-through path and the cache sync handle it identically.
    """
    refresh_token = decrypt_refresh_token(conn.refresh_token_encrypted)
    creds = gcal_client.credentials_from_refresh_token(refresh_token)
    service = gcal_client.build_calendar_service(creds)
    merged: list[dict] = []
    for cal in selected:
        raw_items = gcal_client.list_events_in_range(
            service, cal.google_calendar_id, start_utc, end_utc
        )
        merged.extend(gcal_client.normalize_events_response(raw_items, cal.google_calendar_id))
    return merged


async def list_events_for_day(db: AsyncSession, user_id: str, d: date) -> list[dict]:
    """Read-through events.list per RESEARCH Pattern 3.

    Returns ``[]`` (NOT raising) when the connection is missing or in any
    state other than ``active``. Empty list != reauth_required (D-21) — only
    a caught ``GCalReauthRequired`` flips status.
    """
    conn = await _get_connection(db, user_id)
    if conn is None or conn.status != "active":
        return []

    selected = await _selected_calendars(db, user_id)
    if not selected:
        return []

    start_utc, end_utc = await day_bounds(db, user_id, d)
    try:
        return _fetch_normalized_events(conn, selected, start_utc, end_utc)
    except gcal_client.GCalReauthRequired as e:
        await _flip_to_reauth_required(db, user_id, str(e))
        return []


# --- Busy cache (#169) ------------------------------------------------------


async def sync_busy_for_user(
    db: AsyncSession, user_id: str, *, local_date: date | None = None
) -> busy.BusySyncResult:
    """Refresh one user's cached busy rollup for the sync window.

    Window: local days ``[today - 7, today + 21]`` inclusive, replaced
    atomically (delete window rows, insert recomputed ones), so re-running with
    unchanged input is idempotent per day. ``local_date`` is injectable for
    tests; production callers leave it unset and use the user's local today.

    Every failure keeps the previous cache and records the reason on the
    connection — a failed refresh must never look like a fresh one.
    """
    conn = await _get_connection(db, user_id)
    if conn is None:
        return busy.BusySyncResult(status=busy.BusySyncStatus.disconnected)
    if conn.status != "active":
        return busy.BusySyncResult(status=busy.BusySyncStatus.inactive, error=conn.cache_sync_error)

    today_local = local_date or await today(db, user_id)
    first_day = today_local - timedelta(days=busy.DEFAULT_PAST_DAYS)
    last_day = today_local + timedelta(days=busy.DEFAULT_FUTURE_DAYS)
    await purge_expired_busy_cache(db, user_id, today_local)

    selected = await _selected_calendars(db, user_id)
    if not selected:
        _record_sync_failure(conn, "no calendars selected")
        await db.flush()
        return busy.BusySyncResult(
            status=busy.BusySyncStatus.no_calendars, error="no calendars selected"
        )

    tz = await user_tz(db, user_id)
    start_utc, end_utc = busy.window_utc(tz, first_day, last_day)
    try:
        events = _fetch_normalized_events(conn, selected, start_utc, end_utc)
    except gcal_client.GCalReauthRequired as e:
        await _flip_to_reauth_required(db, user_id, str(e))
        return busy.BusySyncResult(status=busy.BusySyncStatus.failed, error=_truncate_error(str(e)))
    except Exception as e:
        # Anything else (HttpError, transport, malformed payload) keeps the old
        # cache and records why, so reads degrade to ``stale`` on their own.
        _record_sync_failure(conn, f"{type(e).__name__}: {e}")
        await db.flush()
        logger.exception("GCal busy sync failed user=%s", user_id)
        return busy.BusySyncResult(status=busy.BusySyncStatus.failed, error=_truncate_error(str(e)))

    synced_at = datetime.now(UTC).replace(tzinfo=None)
    days_synced, intervals_synced = await _replace_busy_window(
        db, user_id, tz, events, first_day, last_day, synced_at
    )
    conn.cache_synced_at = synced_at
    conn.cache_sync_error = None
    await db.flush()
    logger.info(
        "GCal busy sync user=%s days=%d intervals=%d",
        user_id,
        days_synced,
        intervals_synced,
    )
    return busy.BusySyncResult(
        status=busy.BusySyncStatus.synced,
        days_synced=days_synced,
        intervals_synced=intervals_synced,
    )


async def _replace_busy_window(
    db: AsyncSession,
    user_id: str,
    tz: ZoneInfo,
    events: list[dict],
    first_day: date,
    last_day: date,
    synced_at: datetime,
) -> tuple[int, int]:
    """Delete and reinsert the whole window's day/interval rows.

    The delete-then-insert is what makes a re-sync idempotent per day and is
    the "replaced per day on each sync" contract from the issue. Empty days
    still get a ``gcal_busy_days`` row so "free" stays distinct from "unknown".
    """
    buckets = busy.bucket_events(events, tz, first_day, last_day)
    await db.execute(
        delete(GCalBusyInterval).where(
            GCalBusyInterval.user_id == user_id,
            GCalBusyInterval.local_date >= first_day,
            GCalBusyInterval.local_date <= last_day,
        )
    )
    await db.execute(
        delete(GCalBusyDay).where(
            GCalBusyDay.user_id == user_id,
            GCalBusyDay.local_date >= first_day,
            GCalBusyDay.local_date <= last_day,
        )
    )

    timezone_name = str(tz)
    day_rows: list[GCalBusyDay] = []
    interval_rows: list[GCalBusyInterval] = []
    d = first_day
    while d <= last_day:
        specs = buckets.get(d, [])
        day_rows.append(
            GCalBusyDay(
                user_id=user_id,
                local_date=d,
                timezone=timezone_name,
                busy_seconds=busy.union_seconds([(spec.starts_at, spec.ends_at) for spec in specs]),
                event_count=len(specs),
                synced_at=synced_at,
            )
        )
        interval_rows.extend(
            GCalBusyInterval(
                user_id=user_id,
                local_date=spec.local_date,
                starts_at=spec.starts_at,
                ends_at=spec.ends_at,
                all_day=spec.all_day,
                source_calendar_id=spec.source_calendar_id,
                source_event_id=spec.source_event_id,
            )
            for spec in specs
        )
        d += timedelta(days=1)

    db.add_all(day_rows)
    if interval_rows:
        db.add_all(interval_rows)
    await db.flush()
    return len(day_rows), len(interval_rows)


async def purge_expired_busy_cache(db: AsyncSession, user_id: str, today_local: date) -> int:
    """Delete one user's cached days older than the retention window."""
    cutoff = today_local - timedelta(days=busy.RETENTION_DAYS)
    intervals = await db.execute(
        delete(GCalBusyInterval).where(
            GCalBusyInterval.user_id == user_id,
            GCalBusyInterval.local_date < cutoff,
        )
    )
    days = await db.execute(
        delete(GCalBusyDay).where(
            GCalBusyDay.user_id == user_id,
            GCalBusyDay.local_date < cutoff,
        )
    )
    await db.flush()
    return int((intervals.rowcount or 0) + (days.rowcount or 0))


async def sync_all_connections(db: AsyncSession) -> None:
    """Scheduler target: refresh every active connection's busy cache.

    Per-user failures are swallowed and logged (like ``ping_all_connections``)
    so one broken connection never starves the rest of the job.
    """
    result = await db.execute(select(GCalConnection).where(GCalConnection.status == "active"))
    for conn in list(result.scalars().all()):
        try:
            await sync_busy_for_user(db, conn.user_id)
        except Exception:
            logger.exception("GCal busy sync failed user=%s", conn.user_id)


async def read_busy_for_day(db: AsyncSession, user_id: str, d: date) -> busy.BusyDay:
    """Cache-only busy/free read for one user-local day — no Google call.

    Status is the contract: only ``ok`` means "the calendar is known". A
    disconnected, reauth-required, never-synced or timezone-shifted day returns
    no intervals at all — ``unknown``, never "free". ``stale`` returns the old
    intervals marked as such so a caller may choose to use them with a caveat.
    """
    conn = await _get_connection(db, user_id)
    if conn is None:
        return busy.BusyDay(local_date=d, status=busy.BusyDayStatus.disconnected)
    if conn.status != "active":
        return busy.BusyDay(
            local_date=d,
            status=_connection_failure_status(conn.status),
            last_error=conn.cache_sync_error,
        )

    tz = await user_tz(db, user_id)
    day_row = (
        await db.execute(
            select(GCalBusyDay).where(
                GCalBusyDay.user_id == user_id,
                GCalBusyDay.local_date == d,
            )
        )
    ).scalar_one_or_none()
    if day_row is None or day_row.timezone != str(tz):
        # Never synced, outside the sync window, or bucketed under a previous
        # timezone — honest "unknown", not free.
        return busy.BusyDay(
            local_date=d,
            status=busy.BusyDayStatus.unknown,
            last_error=conn.cache_sync_error,
        )

    interval_rows = (
        (
            await db.execute(
                select(GCalBusyInterval)
                .where(
                    GCalBusyInterval.user_id == user_id,
                    GCalBusyInterval.local_date == d,
                )
                .order_by(GCalBusyInterval.starts_at, GCalBusyInterval.ends_at)
            )
        )
        .scalars()
        .all()
    )
    is_fresh = conn.cache_synced_at is not None and (
        datetime.now(UTC).replace(tzinfo=None) - conn.cache_synced_at <= busy.STALE_AFTER
    )
    return busy.BusyDay(
        local_date=d,
        status=busy.BusyDayStatus.ok if is_fresh else busy.BusyDayStatus.stale,
        intervals=tuple(
            busy.BusyInterval(
                starts_at=busy.utc_naive_to_local(row.starts_at, tz),
                ends_at=busy.utc_naive_to_local(row.ends_at, tz),
                all_day=row.all_day,
                source_calendar_id=row.source_calendar_id,
                source_event_id=row.source_event_id,
            )
            for row in interval_rows
        ),
        busy_seconds=day_row.busy_seconds,
        synced_at=day_row.synced_at,
        last_error=conn.cache_sync_error,
    )


def _connection_failure_status(status: str) -> busy.BusyDayStatus:
    """Map a stored connection status to the read model's honest non-ok status."""
    if status == "reauth_required":
        return busy.BusyDayStatus.reauth_required
    if status == "revoked":
        return busy.BusyDayStatus.revoked
    return busy.BusyDayStatus.unknown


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
