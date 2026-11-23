"""Gmail connection lifecycle and the bounded evidence sync (ADR-0055, #353).

The connection is a *separate* Google grant from Calendar: same OAuth client,
only ``gmail.readonly``, its own encrypted refresh token and its own callback.
This module owns connect / status / reauth / disconnect and the scheduler pass.

The pass is bounded and never holds a write transaction across the network: it
reads the connection, commits, fetches (in a thread), then writes the evidence
and the new cursor in one commit. A crashed pass leaves the cursor untouched and
the message-id identity of the evidence makes the replay idempotent.

The import window is 24 months. First connect backfills the broad query over
the first six months (paged, newest first, capped per pass), then extends once
backward from bank / card senders only (``backfill_extend_before``); existing
connections extend the same way. Once complete the sync reads incrementally
from the history watermark and falls back to a capped query re-scan when Gmail
says the history expired. Email bodies are evidence: they are never logged and
never returned from here.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import jwt
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture import evidence, gmail_client, processor
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.gmail_query import (
    build_amazon_pay_query,
    build_extension_query,
    build_query,
)
from app.domains.finance.capture.models import FinanceGmailConnection, FinanceImportCursor
from app.domains.finance.capture.schemas import (
    GmailBackfillStatus,
    GmailConnectionStatus,
    GmailExtractionStatus,
)

logger = logging.getLogger(__name__)

OAUTH_STATE_TTL = timedelta(minutes=5)
_OAUTH_STATE_PURPOSE = "finance_gmail_oauth_state"

# The single 24-month import window (owner decision, ADR-0055 Addendum #4, #523).
BACKFILL_WINDOW = timedelta(days=730)
# How far back the broad (keywords + merchants) query reaches; older mail inside
# BACKFILL_WINDOW is read from bank / card senders only (the backward extension).
BROAD_QUERY_WINDOW = timedelta(days=183)
# Safety margin before the last point the history watermark was known complete.
HISTORY_OVERLAP = timedelta(days=1)
# A message Gmail keeps failing to return is given up on after this many passes.
MAX_FETCH_ATTEMPTS = 3

_in_flight: set[str] = set()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _truncate_error(reason: str | None) -> str:
    return (reason or "")[:240]


# --- OAuth state (CSRF) -------------------------------------------------------


def make_oauth_state(user_id: str, nonce: str | None = None) -> str:
    """Signed short-lived state for the finance Gmail grant (Calendar untouched).

    ``aud`` keeps the state from doubling as a bearer token (``decode_token``
    rejects any token carrying an audience). ``nonce`` ties the state to the
    browser that asked for it: the same value rides in an HttpOnly cookie and
    the callback requires both, so a victim cannot be tricked into connecting
    an attacker's mailbox.
    """
    payload = {
        "sub": user_id,
        "purpose": _OAUTH_STATE_PURPOSE,
        "aud": _OAUTH_STATE_PURPOSE,
        "exp": datetime.now(UTC) + OAUTH_STATE_TTL,
    }
    if nonce:
        payload["nonce"] = nonce
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def verify_oauth_state(state: str, nonce: str | None = None) -> str:
    """Return the owner id; with ``nonce`` given it must equal the state's."""
    try:
        payload = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=_OAUTH_STATE_PURPOSE,
        )
    except jwt.PyJWTError as exc:
        raise ValueError(f"invalid oauth state: {exc}") from exc
    if payload.get("purpose") != _OAUTH_STATE_PURPOSE:
        raise ValueError("oauth state purpose mismatch")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise ValueError("oauth state missing sub")
    if nonce is not None:
        claimed = payload.get("nonce")
        if not nonce or not isinstance(claimed, str) or not hmac.compare_digest(claimed, nonce):
            raise ValueError("oauth state is not bound to this browser")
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
        extraction=GmailExtractionStatus(**await processor.extraction_progress(db, user_id)),
    )


async def connect(db: AsyncSession, user_id: str, code: str) -> FinanceGmailConnection:
    """Exchange the OAuth code for an encrypted finance-only Gmail connection.

    A first connect starts the backfill (broad six months, then the 24-month
    bank-sender extension). A reconnect (after ``reauth_required``) to the same
    mailbox swaps the credential in place and keeps the sync position, an
    in-flight extension included; a different mailbox restarts the backfill.
    Stored evidence is untouched.
    """
    creds = await asyncio.to_thread(gmail_client.exchange_code, code)
    refresh_token = creds.refresh_token
    if not refresh_token:
        raise ValueError("Google did not return a refresh_token")
    email = await asyncio.to_thread(gmail_client.fetch_account_email, creds)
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
            backfill_window_start=now.date() - BROAD_QUERY_WINDOW,
            backfill_extend_before=None,
            backfill_imported=0,
        )
        db.add(connection)
    else:
        if email and connection.email and email.lower() != connection.email.lower():
            # A different mailbox: the old history id, page token and counters
            # mean nothing there. Start its backfill from scratch.
            connection.history_id = None
            connection.history_synced_at = None
            connection.rescan_from = None
            connection.fetch_retries = None
            connection.last_synced_at = None
            connection.backfill_page_token = None
            connection.backfill_state = "running"
            connection.backfill_window_start = now.date() - BROAD_QUERY_WINDOW
            connection.backfill_extend_before = None
            connection.backfill_imported = 0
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


async def _store_emails(db: AsyncSession, user_id: str, emails, report: SyncReport) -> None:
    for email in emails:
        try:
            # A savepoint per message: one bad row never strands the pass.
            async with db.begin_nested():
                stored = await evidence.store_email(db, user_id, email)
        except IntegrityError:
            stored = False
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "finance gmail evidence write failed user=%s message=%s error=%s",
                user_id,
                email.message_id,
                type(exc).__name__,
            )
            report.failed += 1
            continue
        if stored:
            report.stored += 1
        else:
            report.duplicates += 1


async def _settle_failed(
    db: AsyncSession,
    conn: FinanceGmailConnection,
    user_id: str,
    failed_ids,
    report: SyncReport,
    *,
    scope: str = "",
) -> bool:
    """Retry Gmail-refused messages next pass (True = hold the cursors); give up on a
    permanently failing one with a failed evidence stub so it cannot block forever.

    ``scope`` keeps each pass's counts apart in the one ``fetch_retries`` store (the
    main sync uses ``""``, the Amazon Pay re-read ``"apay:"``): a pass rewrites only
    its own entries, so neither resets the other's attempts.
    """
    stored = json.loads(conn.fetch_retries or "{}")

    def mine(key: str) -> bool:
        return key.startswith(scope) if scope else not key.startswith(_SCOPED_PREFIXES)

    previous = {key[len(scope) :]: count for key, count in stored.items() if mine(key)}
    others = {key: count for key, count in stored.items() if not mine(key)}
    retries: dict[str, int] = {}
    hold = False
    for message_id in failed_ids:
        attempts = previous.get(message_id, 0) + 1
        if attempts >= MAX_FETCH_ATTEMPTS:
            try:
                async with db.begin_nested():
                    await evidence.store_failed_stub(db, user_id, message_id)
            except IntegrityError:
                pass
            report.failed += 1
        else:
            retries[message_id] = attempts
            hold = True
    merged = {**others, **{f"{scope}{key}": count for key, count in retries.items()}}
    conn.fetch_retries = json.dumps(merged) if merged else None
    return hold


AMAZON_PAY_SOURCE = "amazonpay-reread"
_AMAZON_PAY_DONE = "done"
_AMAZON_PAY_PAGE = "page:"
_AMAZON_PAY_SCOPE = "apay:"
_SCOPED_PREFIXES = (_AMAZON_PAY_SCOPE,)
# A page token that would not fit the marker's watermark (128) ends the re-read.
_MAX_PAGE_TOKEN = 128 - len(_AMAZON_PAY_PAGE)


async def _amazon_pay_marker(db: AsyncSession, user_id: str) -> FinanceImportCursor | None:
    return (
        await db.execute(
            select(FinanceImportCursor).where(
                FinanceImportCursor.user_id == user_id,
                FinanceImportCursor.source == AMAZON_PAY_SOURCE,
            )
        )
    ).scalar_one_or_none()


async def reread_amazon_pay(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=None,
    max_messages: int = gmail_client.DEFAULT_MAX_MESSAGES,
) -> None:
    """Read the owner's Amazon Pay mail over the import window once (#544).

    Incremental sync keeps only new mail, so Amazon Pay mail that arrived before
    ``amazonpay`` joined the sender search is never fetched by it. This pages that
    mail through the normal evidence path (already-stored ids are skipped), one
    capped page per call, once the owner's own backfill is done. A
    ``finance_import_cursors`` marker (source ``amazonpay-reread``) holds the next
    page, then ``done``, so a re-run adds nothing. Never raises.
    """
    if user_id in _in_flight:
        return  # a sync for this owner is running; the next pass re-reads
    _in_flight.add(user_id)
    try:
        await _reread_amazon_pay(db, user_id, fetcher=fetcher, max_messages=max_messages)
    finally:
        _in_flight.discard(user_id)


async def _reread_amazon_pay(db: AsyncSession, user_id: str, *, fetcher, max_messages: int) -> None:
    fetcher = fetcher or gmail_client.fetch_pass
    try:
        conn = await get_connection(db, user_id)
        if conn is None or conn.status != "active":
            return
        if conn.backfill_state != "done" or not conn.history_id:
            return
        conn_id = conn.id
        token = decrypt_secret(conn.refresh_token_encrypted)
        window_start = _utcnow().date() - BACKFILL_WINDOW
        marker = await _amazon_pay_marker(db, user_id)
        if marker is not None and marker.watermark == _AMAZON_PAY_DONE:
            return
        page = None
        if marker is not None and (marker.watermark or "").startswith(_AMAZON_PAY_PAGE):
            page = marker.watermark[len(_AMAZON_PAY_PAGE) :]
        conn = await db.get(FinanceGmailConnection, conn_id)
        if conn is None:
            return
        plan = {
            "mode": "backfill",
            "query": build_amazon_pay_query(window_start),
            "page_token": page,
            "history_id": conn.history_id,
            "since": window_start,
        }
        known_ids = await evidence.stored_message_ids(db, user_id)
        await db.commit()  # no network call inside a write transaction
        result = await asyncio.to_thread(
            fetcher, token, known_ids=known_ids, max_messages=max_messages, **plan
        )
        conn = await db.get(FinanceGmailConnection, conn_id)
        if conn is None:
            return
        report = SyncReport(status="synced", mode="backfill", listed=result.listed)
        await _store_emails(db, user_id, result.emails, report)
        marker = await _amazon_pay_marker(db, user_id)  # the commit above expired it
        hold = await _settle_failed(
            db, conn, user_id, result.failed_ids, report, scope=_AMAZON_PAY_SCOPE
        )
        if not hold:
            if marker is None:
                marker = FinanceImportCursor(user_id=user_id, source=AMAZON_PAY_SOURCE)
                db.add(marker)
            next_page = result.page_token
            if next_page is not None and len(next_page) > _MAX_PAGE_TOKEN:
                logger.warning(
                    "finance amazon pay re-read stops: page token too long user=%s", user_id
                )
            done = next_page is None or len(next_page) > _MAX_PAGE_TOKEN
            marker.watermark = _AMAZON_PAY_DONE if done else f"{_AMAZON_PAY_PAGE}{next_page}"
            marker.last_synced_at = _utcnow()
        await db.flush()
        if report.stored:
            write_effect(EffectResource.finance)
        await db.commit()
        logger.info(
            "finance amazon pay re-read user=%s listed=%d stored=%d",
            user_id,
            report.listed,
            report.stored,
        )
    except Exception as exc:  # noqa: BLE001 - the next pass retries; never crash the sync
        await db.rollback()
        logger.warning(
            "finance amazon pay re-read failed user=%s error=%s", user_id, type(exc).__name__
        )


async def sync_user(
    db: AsyncSession,
    user_id: str,
    *,
    fetcher=None,
    max_messages: int = gmail_client.DEFAULT_MAX_MESSAGES,
) -> SyncReport:
    """One bounded Gmail pass for one owner (backfill page(s) or incremental)."""
    if user_id in _in_flight:
        return SyncReport(status="busy")
    _in_flight.add(user_id)
    try:
        return await _sync_user(
            db, user_id, fetcher=fetcher or gmail_client.fetch_pass, max_messages=max_messages
        )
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
    window_start: date = conn.backfill_window_start or (today - BROAD_QUERY_WINDOW)
    if (
        conn.backfill_state == "done"
        and conn.history_id
        and conn.backfill_extend_before is None
        and window_start > today - BACKFILL_WINDOW
    ):
        # One-time backward extension to the 24-month window: the broad window
        # start becomes the exclusive upper bound of the bank-sender listing.
        # The history watermark is untouched, so the next incremental pass
        # still covers everything that arrived meanwhile.
        conn.backfill_extend_before = window_start
        window_start = today - BACKFILL_WINDOW
        conn.backfill_window_start = window_start
        conn.backfill_state = "running"
        conn.backfill_page_token = None
    extend_before = conn.backfill_extend_before
    incremental = conn.backfill_state == "done" and bool(conn.history_id)
    mode = "incremental" if incremental else "backfill"
    if incremental:
        # The window starts where the history watermark was last known complete.
        since = (
            max(window_start, conn.history_synced_at.date() - HISTORY_OVERLAP)
            if conn.history_synced_at
            else window_start
        )
    else:
        since = window_start
    query = (
        build_extension_query(window_start, extend_before)
        if extend_before is not None
        else build_query(conn.rescan_from or window_start)
    )
    plan = {
        "mode": mode,
        "query": query,
        "page_token": None if incremental else conn.backfill_page_token,
        "history_id": conn.history_id,
        "since": since,
    }
    known_ids = await evidence.stored_message_ids(db, user_id)
    history_synced_at = conn.history_synced_at
    pass_started = _utcnow()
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
        # Log the type only: provider/driver messages can carry message text.
        logger.warning("finance gmail sync failed user=%s error=%s", user_id, type(exc).__name__)
        await _record_error(db, conn_id, f"{type(exc).__name__}: {exc}")
        await db.commit()
        return SyncReport(status="failed", mode=mode, error=_truncate_error(str(exc)))

    conn = await db.get(FinanceGmailConnection, conn_id)
    if conn is None:  # disconnected while the pass was reading
        return SyncReport(status="disconnected", mode=mode)

    report = SyncReport(status="synced", mode=mode, listed=result.listed)
    await _store_emails(db, user_id, result.emails, report)

    # Messages Gmail would not return: retry next pass (cursors held), then give
    # up on a permanently failing one with a failed evidence stub so it cannot
    # block progress forever.
    hold = await _settle_failed(db, conn, user_id, result.failed_ids, report)

    if mode == "backfill":
        conn.backfill_imported += report.stored
    if conn.history_id is None and result.history_id:
        # First seed: history covers everything that arrives from now on.
        conn.history_id = result.history_id
        conn.history_synced_at = pass_started
    if result.history_expired:
        # Gmail dropped the history: re-scan the query from just before the last
        # complete point through the backfill machinery (bounded, idempotent).
        anchor = (history_synced_at.date() if history_synced_at else window_start) - HISTORY_OVERLAP
        conn.backfill_state = "running"
        conn.rescan_from = max(window_start, anchor)
        conn.backfill_page_token = None
        conn.history_id = result.history_id
        conn.history_synced_at = pass_started
    elif hold:
        pass
    elif mode == "backfill":
        conn.backfill_page_token = result.page_token
        if result.backfill_done:
            conn.backfill_state = "done"
            conn.backfill_extend_before = None
            conn.rescan_from = None
            report.backfill_done = True
    else:
        conn.history_id = result.history_id or conn.history_id
        if result.history_drained:
            conn.history_synced_at = pass_started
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
                await reread_amazon_pay(db, user_id)
                # Read what was just stored (#354); the extraction job is the
                # backstop, so a failure here never fails the sync.
                await processor.run_after_sync(db, user_id)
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
            await reread_amazon_pay(db, user_id)
            await processor.run_after_sync(db, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("finance gmail manual sync failed user=%s", user_id)
