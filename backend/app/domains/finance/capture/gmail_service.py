"""Gmail connection lifecycle and the bounded evidence sync (ADR-0055, #353).

The connection is a *separate* Google grant from Calendar: same OAuth client,
only ``gmail.readonly``, its own encrypted refresh token and its own callback.
This module owns connect / status / reauth / disconnect and the scheduler pass.

The pass is bounded and never holds a write transaction across the network: it
reads the connection, commits, fetches (in a thread), then writes the evidence
and the new cursor in one commit. A crashed pass leaves the cursor untouched and
the message-id identity of the evidence makes the replay idempotent.

First connect backfills six months (paged, newest first, capped per pass);
once complete the sync reads incrementally from the history watermark and falls
back to a capped query re-scan when Gmail says the history expired. Email
bodies are evidence: they are never logged and never returned from here.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import jwt
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture import evidence, gmail_client
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.gmail_query import build_query
from app.domains.finance.capture.models import FinanceGmailConnection
from app.domains.finance.capture.schemas import GmailBackfillStatus, GmailConnectionStatus

logger = logging.getLogger(__name__)

OAUTH_STATE_TTL = timedelta(minutes=5)
_OAUTH_STATE_PURPOSE = "finance_gmail_oauth_state"

# The first import reaches six months back (owner decision, ADR-0055 Addendum #4).
BACKFILL_WINDOW = timedelta(days=183)
# When Gmail's history expired, re-scan from shortly before the last good sync.
RESCAN_OVERLAP = timedelta(days=2)

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _truncate_error(reason: str | None) -> str:
    return (reason or "")[:240]


# --- OAuth state (CSRF) -------------------------------------------------------


def make_oauth_state(user_id: str) -> str:
    """Signed short-lived state for the finance Gmail grant (Calendar untouched)."""
    payload = {
        "sub": user_id,
        "purpose": _OAUTH_STATE_PURPOSE,
        "exp": datetime.now(UTC) + OAUTH_STATE_TTL,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def verify_oauth_state(state: str) -> str:
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ValueError(f"invalid oauth state: {exc}") from exc
    if payload.get("purpose") != _OAUTH_STATE_PURPOSE:
        raise ValueError("oauth state purpose mismatch")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ValueError("oauth state missing sub")
    return sub


# --- Connection lifecycle -----------------------------------------------------


async def get_connection(db: AsyncSession, user_id: str) -> FinanceGmailConnection | None:
    result = await db.execute(
        select(FinanceGmailConnection).where(FinanceGmailConnection.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_status(db: AsyncSession, user_id: str) -> GmailConnectionStatus:
    conn = await get_connection(db, user_id)
    if conn is None:
        return GmailConnectionStatus(status="disconnected")
    return GmailConnectionStatus(
        status=conn.status,
        email=conn.email,
        last_synced_at=conn.last_synced_at,
        last_error=conn.last_sync_error,
        backfill=GmailBackfillStatus(
            state=conn.backfill_state,
            imported=conn.backfill_imported,
            window_start=conn.backfill_window_start,
        ),
    )


async def connect(db: AsyncSession, user_id: str, code: str) -> FinanceGmailConnection:
    """Exchange the OAuth code for an encrypted finance-only Gmail connection.

    A first connect starts the six-month backfill. A reconnect (after
    ``reauth_required``) swaps the credential in place and keeps the sync
    position, so history and the backfill resume; stored evidence is untouched.
    """
    creds = gmail_client.exchange_code(code)
    refresh_token = creds.refresh_token
    if not refresh_token:
        raise ValueError("Google did not return a refresh_token")
    email = gmail_client.fetch_account_email(creds)
    scopes = " ".join(getattr(creds, "scopes", None) or gmail_client.GMAIL_SCOPES)
    now = _utcnow()

    connection = await get_connection(db, user_id)
    if connection is None:
        connection = FinanceGmailConnection(
            user_id=user_id,
            email=email or "",
            refresh_token_encrypted=encrypt_secret(refresh_token),
            scopes=scopes,
            status="active",
            connected_at=now,
            backfill_state="running",
            backfill_window_start=now.date() - BACKFILL_WINDOW,
            backfill_imported=0,
        )
        db.add(connection)
    else:
        connection.email = email or connection.email
        connection.refresh_token_encrypted = encrypt_secret(refresh_token)
        connection.scopes = scopes
        connection.status = "active"
        connection.last_sync_error = None
    await db.flush()
    write_effect(EffectResource.finance)
    logger.info("finance gmail connected user=%s", user_id)
    return connection


async def disconnect(db: AsyncSession, user_id: str) -> None:
    """Delete the credential (and the sync position). Evidence stays."""
    await db.execute(
        delete(FinanceGmailConnection).where(FinanceGmailConnection.user_id == user_id)
    )
    write_effect(EffectResource.finance)
    logger.info("finance gmail disconnected user=%s", user_id)


async def _flip_to_reauth_required(db: AsyncSession, conn_id: str, reason: str) -> None:
    conn = await db.get(FinanceGmailConnection, conn_id)
    if conn is None:
        return
    conn.status = "reauth_required"
    conn.last_sync_error = _truncate_error(reason)
    await db.flush()
    write_effect(EffectResource.finance)
    logger.warning("finance gmail reauth_required user=%s", conn.user_id)


async def _record_error(db: AsyncSession, conn_id: str, reason: str) -> None:
    conn = await db.get(FinanceGmailConnection, conn_id)
    if conn is None:
        return
    conn.last_sync_error = _truncate_error(reason)
    await db.flush()


# --- The sync pass ------------------------------------------------------------


@dataclass
class SyncReport:
    status: str  # synced | disconnected | reauth_required | failed | busy
    mode: str | None = None
    listed: int = 0
    stored: int = 0
    duplicates: int = 0
    failed: int = 0
    error: str | None = None
    backfill_done: bool = False


async def sync_user(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=gmail_client.fetch_pass,
    max_messages: int = gmail_client.DEFAULT_MAX_MESSAGES,
) -> SyncReport:
    """One bounded Gmail pass for one owner (backfill page(s) or incremental)."""
    if user_id in _in_flight:
        return SyncReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _sync_user(db, user_id, fetcher=fetcher, max_messages=max_messages)
    finally:
        _in_flight.discard(user_id)


async def _sync_user(db: AsyncSession, user_id: str, *, fetcher, max_messages: int) -> SyncReport:
    conn = await get_connection(db, user_id)
    if conn is None:
        return SyncReport(status="disconnected")
    if conn.status != "active":
        return SyncReport(status=conn.status, error=conn.last_sync_error)

    conn_id = conn.id
    try:
        token = decrypt_secret(conn.refresh_token_encrypted)
    except Exception as exc:  # noqa: BLE001 - a rotated JWT secret must re-auth, not crash
        logger.warning("finance gmail token decrypt failed user=%s", user_id)
        await _flip_to_reauth_required(
            db, conn_id, "Stored Gmail token cannot be decrypted; reconnect Gmail."
        )
        await db.commit()
        return SyncReport(status="reauth_required", error=_truncate_error(str(exc)))

    today = _utcnow().date()
    window_start: date = conn.backfill_window_start or (today - BACKFILL_WINDOW)
    incremental = conn.backfill_state == "done" and bool(conn.history_id)
    mode = "incremental" if incremental else "backfill"
    since = (
        max(window_start, conn.last_synced_at.date() - RESCAN_OVERLAP)
        if incremental and conn.last_synced_at
        else window_start
    )
    plan = {
        "mode": mode,
        "query": build_query(window_start),
        "page_token": None if incremental else conn.backfill_page_token,
        "history_id": conn.history_id,
        "since": since,
    }
    known_ids = await evidence.stored_message_ids(db, user_id)
    last_synced_at = conn.last_synced_at
    # End the read transaction: the network call must not hold the SQLite writer.
    await db.commit()

    try:
        result = await asyncio.to_thread(
            fetcher, token, known_ids=known_ids, max_messages=max_messages, **plan
        )
    except gmail_client.GmailReauthRequired as exc:
        await _flip_to_reauth_required(db, conn_id, str(exc))
        await db.commit()
        return SyncReport(status="reauth_required", mode=mode, error=_truncate_error(str(exc)))
    except Exception as exc:  # noqa: BLE001 - a pass must never crash the scheduler
        if not isinstance(exc, gmail_client.GmailCaptureError):
            logger.exception("finance gmail sync crashed user=%s", user_id)
        else:
            logger.warning("finance gmail sync failed user=%s error=%s", user_id, exc)
        await _record_error(db, conn_id, f"{type(exc).__name__}: {exc}")
        await db.commit()
        return SyncReport(status="failed", mode=mode, error=_truncate_error(str(exc)))

    conn = await db.get(FinanceGmailConnection, conn_id)
    if conn is None:  # disconnected while the pass was reading
        return SyncReport(status="disconnected", mode=mode)

    report = SyncReport(status="synced", mode=mode, listed=result.listed)
    for email in result.emails:
        try:
            # A savepoint per message: one bad row never strands the pass.
            async with db.begin_nested():
                stored = await evidence.store_email(db, user_id, email)
        except IntegrityError:
            stored = False
        except Exception:  # noqa: BLE001
            logger.exception(
                "finance gmail evidence write failed user=%s message=%s", user_id, email.message_id
            )
            report.failed += 1
            continue
        if stored:
            report.stored += 1
        else:
            report.duplicates += 1

    conn.backfill_imported += report.stored
    if result.history_expired:
        # Gmail dropped the history: re-scan the query from just before the last
        # good sync through the backfill machinery (bounded, idempotent).
        rescan_from = (last_synced_at.date() if last_synced_at else window_start) - RESCAN_OVERLAP
        conn.backfill_state = "running"
        conn.backfill_window_start = max(window_start, rescan_from)
        conn.backfill_page_token = None
        conn.history_id = result.history_id
    elif mode == "backfill":
        conn.backfill_page_token = result.page_token
        conn.history_id = conn.history_id or result.history_id
        if result.backfill_done:
            conn.backfill_state = "done"
            report.backfill_done = True
    else:
        conn.history_id = result.history_id or conn.history_id
    conn.backfill_window_start = conn.backfill_window_start or window_start
    conn.last_synced_at = _utcnow()
    conn.last_sync_error = None
    await db.flush()
    if report.stored:
        write_effect(EffectResource.finance)
    await db.commit()
    logger.info(
        "finance gmail sync user=%s mode=%s listed=%d stored=%d duplicates=%d failed=%d",
        user_id,
        mode,
        report.listed,
        report.stored,
        report.duplicates,
        report.failed,
    )
    return report


async def sync_all_connections() -> dict[str, int]:
    """Scheduler target: one bounded pass per active connection, per-user commit.

    A failure for one owner is logged and swallowed; it never stops the others.
    """
    from app.core.db import async_session

    async with async_session() as db:
        result = await db.execute(
            select(FinanceGmailConnection.user_id).where(FinanceGmailConnection.status == "active")
        )
        user_ids = list(result.scalars().all())

    summary = {"users": 0, "stored": 0, "failed": 0}
    for user_id in user_ids:
        try:
            async with async_session() as db:
                report = await sync_user(db, user_id)
        except Exception:  # noqa: BLE001
            logger.exception("finance gmail pass failed user=%s", user_id)
            summary["failed"] += 1
            continue
        summary["users"] += 1
        summary["stored"] += report.stored
        if report.status == "failed":
            summary["failed"] += 1
    return summary


async def run_user_sync(user_id: str) -> None:
    """Background target for the owner-triggered "sync now"; never raises."""
    from app.core.db import async_session

    try:
        async with async_session() as db:
            await sync_user(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance gmail manual sync failed user=%s", user_id)
