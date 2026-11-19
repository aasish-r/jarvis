"""Gmail connection lifecycle, crypto, reauth and the REST/callback surface (#353).

Google is stubbed at the ``gmail_client`` boundary, so nothing touches the
network. Pins: the refresh token is encrypted at rest, the connection is
separate from Calendar, ``invalid_grant`` is a status transition, disconnect
deletes the credential and keeps the evidence.
"""

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock

import jwt
import pytest
from sqlalchemy import select

from app.config import Settings, settings
from app.core.effects import begin_effects, drain_effects
from app.domains.finance.capture import gmail_client, gmail_service
from app.domains.finance.capture.crypto import (
    decrypt_body,
    decrypt_secret,
    encrypt_body,
    encrypt_secret,
)
from app.domains.finance.capture.models import FinanceGmailConnection, FinanceSourceRecord

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture(autouse=True)
def _origin(monkeypatch):
    monkeypatch.setattr(settings, "frontend_origin", "")
    monkeypatch.setattr(settings, "google_oauth_client_id", "client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "client-secret")
    monkeypatch.setattr(
        settings, "google_oauth_redirect_uri", "https://jarvis.example/auth/google/callback"
    )
    monkeypatch.setattr(settings, "google_finance_oauth_redirect_uri", "")


def _patch_oauth(monkeypatch, *, email="money@example.com", refresh_token="refresh-token-1"):
    class Creds:
        pass

    creds = Creds()
    creds.refresh_token = refresh_token
    monkeypatch.setattr(gmail_client, "exchange_code", lambda code: creds)
    monkeypatch.setattr(gmail_client, "fetch_account_email", lambda credentials: email)


async def _connection(db, user_id, *, token="refresh-token-1", status="active", **extra):
    connection = FinanceGmailConnection(
        user_id=user_id,
        email="money@example.com",
        refresh_token_encrypted=encrypt_secret(token),
        scopes=" ".join(gmail_client.GMAIL_SCOPES),
        status=status,
        connected_at=datetime.now(UTC).replace(tzinfo=None),
        **extra,
    )
    db.add(connection)
    await db.flush()
    return connection


async def _evidence(db, user_id, message_id="m1") -> FinanceSourceRecord:
    record = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id=message_id,
        sender="HDFC Bank <alerts@hdfcbank.net>",
        subject="Transaction alert",
        received_at=datetime(2026, 10, 26, 14, 0),
        raw_body_encrypted=encrypt_body("raw alert body"),
    )
    db.add(record)
    await db.flush()
    return record


def test_capture_crypto_roundtrips_secret_and_body():
    encrypted_secret = encrypt_secret("refresh-token-1")
    assert encrypted_secret != b"refresh-token-1"
    assert decrypt_secret(encrypted_secret) == "refresh-token-1"

    encrypted_body = encrypt_body("Rs 6,000 spent on card ending 2210")
    assert decrypt_body(encrypted_body) == "Rs 6,000 spent on card ending 2210"
    assert b"Rs 6,000" not in encrypted_body


def test_oauth_state_roundtrip_and_rejections():
    state = gmail_service.make_oauth_state("user-1")
    assert gmail_service.verify_oauth_state(state) == "user-1"
    with pytest.raises(ValueError):
        gmail_service.verify_oauth_state("not-a-token")
    wrong_purpose = jwt.encode(
        {
            "sub": "user-1",
            "purpose": "gcal_oauth_state",
            "exp": datetime.now(UTC) + gmail_service.OAUTH_STATE_TTL,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        gmail_service.verify_oauth_state(wrong_purpose)


def test_finance_redirect_derives_from_calendar_and_never_falls_back_to_it():
    derived = Settings(google_oauth_redirect_uri="https://jarvis.local/auth/google/callback")
    assert (
        derived.finance_google_redirect_uri == "https://jarvis.local/auth/google/finance/callback"
    )

    explicit = Settings(
        google_oauth_redirect_uri="https://jarvis.local/wrong",
        google_finance_oauth_redirect_uri="https://jarvis.local/auth/google/finance/callback",
    )
    assert explicit.finance_google_redirect_uri.endswith("/auth/google/finance/callback")

    with pytest.raises(ValueError, match="GOOGLE_FINANCE_OAUTH_REDIRECT_URI"):
        _ = Settings(
            google_oauth_redirect_uri="https://jarvis.local/wrong"
        ).finance_google_redirect_uri


def test_consent_url_requests_only_gmail_readonly_on_the_finance_redirect():
    url = gmail_client.build_authorization_url("signed-state")
    assert "gmail.readonly" in url
    assert "calendar" not in url
    assert "auth%2Fgoogle%2Ffinance%2Fcallback" in url
    assert "state=signed-state" in url
    assert "access_type=offline" in url


async def test_first_connect_persists_an_encrypted_connection_and_starts_the_backfill(
    db, sample_user, monkeypatch
):
    _patch_oauth(monkeypatch)
    begin_effects()
    connection = await gmail_service.connect(db, sample_user.id, "auth-code")
    effects = drain_effects()

    assert "finance" in effects
    assert connection.status == "active"
    assert connection.email == "money@example.com"
    assert connection.scopes == gmail_client.GMAIL_SCOPES[0]
    assert decrypt_secret(connection.refresh_token_encrypted) == "refresh-token-1"
    assert connection.backfill_state == "running"
    assert connection.backfill_imported == 0
    assert connection.backfill_window_start is not None
    window_days = (datetime.now(UTC).date() - connection.backfill_window_start).days
    assert 180 <= window_days <= 186  # the broad query reaches six months; the extension follows
    assert connection.backfill_extend_before is None


async def test_reconnect_swaps_the_credential_in_place_and_keeps_evidence(
    db, sample_user, monkeypatch
):
    await _evidence(db, sample_user.id)
    connection = await _connection(
        db,
        sample_user.id,
        status="reauth_required",
        history_id="777",
        backfill_state="running",
        backfill_window_start=date(2024, 11, 19),
        backfill_extend_before=date(2026, 5, 20),
        backfill_page_token="t1",
        backfill_imported=42,
        last_sync_error="invalid_grant",
    )
    _patch_oauth(monkeypatch, refresh_token="refresh-token-2")

    again = await gmail_service.connect(db, sample_user.id, "auth-code")

    assert again.id == connection.id
    assert again.status == "active" and again.last_sync_error is None
    assert decrypt_secret(again.refresh_token_encrypted) == "refresh-token-2"
    assert again.history_id == "777" and again.backfill_state == "running"
    assert again.backfill_imported == 42
    # An in-flight 24-month extension keeps its position across a reauth.
    assert again.backfill_extend_before == date(2026, 5, 20)
    assert again.backfill_window_start == date(2024, 11, 19)
    assert again.backfill_page_token == "t1"
    stored = (await db.execute(select(FinanceSourceRecord))).scalars().all()
    assert len(stored) == 1


async def test_connect_without_a_refresh_token_is_rejected(db, sample_user, monkeypatch):
    _patch_oauth(monkeypatch, refresh_token="")
    with pytest.raises(ValueError, match="refresh_token"):
        await gmail_service.connect(db, sample_user.id, "auth-code")


async def test_disconnect_deletes_the_credential_but_keeps_the_evidence(
    db, sample_user, monkeypatch
):
    _patch_oauth(monkeypatch)
    await gmail_service.connect(db, sample_user.id, "auth-code")
    await _evidence(db, sample_user.id)

    begin_effects()
    await gmail_service.disconnect(db, sample_user.id)
    assert "finance" in drain_effects()

    assert await gmail_service.get_connection(db, sample_user.id) is None
    records = (await db.execute(select(FinanceSourceRecord))).scalars().all()
    assert len(records) == 1  # the owner wipes evidence separately


async def test_status_reports_disconnected_active_and_reauth(db, sample_user):
    disconnected = await gmail_service.get_status(db, sample_user.id)
    assert disconnected.status == "disconnected"
    assert disconnected.email is None
    assert disconnected.backfill.state == "idle"

    connection = await _connection(
        db,
        sample_user.id,
        backfill_window_start=date(2026, 5, 16),
        backfill_imported=12,
    )
    active = await gmail_service.get_status(db, sample_user.id)
    assert active.status == "active"
    assert active.email == "money@example.com"
    assert active.last_synced_at is None
    assert active.backfill.state == "running"
    assert active.backfill.imported == 12
    assert active.backfill.window_start == date(2026, 5, 16)

    connection.status = "reauth_required"
    connection.last_sync_error = "invalid_grant"
    await db.flush()
    reauth = await gmail_service.get_status(db, sample_user.id)
    assert reauth.status == "reauth_required"
    assert reauth.last_error == "invalid_grant"


# --- REST ---------------------------------------------------------------------


@pytest.fixture
async def auth(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "gmail@example.com", "password": PASSWORD, "name": "Money"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_connection_route_contract_shape(client, db, auth):
    headers, user_id = auth

    disconnected = await client.get("/api/finance/gmail/connection", headers=headers)
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json()["status"] == "disconnected"
    assert disconnected.json()["backfill"] == {"state": "idle", "imported": 0, "window_start": None}

    await _connection(db, user_id, backfill_window_start=date(2026, 5, 16))
    active = (await client.get("/api/finance/gmail/connection", headers=headers)).json()
    assert active["status"] == "active"
    assert active["email"] == "money@example.com"
    assert active["last_synced_at"] is None
    assert active["backfill"] == {"state": "running", "imported": 0, "window_start": "2026-05-16"}
    assert "refresh" not in str(active).lower()


async def test_connect_route_returns_the_consent_url(client, auth):
    headers, user_id = auth
    response = await client.get("/api/finance/gmail/connect", headers=headers)
    assert response.status_code == 200, response.text
    auth_url = response.json()["auth_url"]
    assert "gmail.readonly" in auth_url
    state = auth_url.split("state=")[1].split("&")[0]
    cookie = response.headers["set-cookie"]
    nonce = cookie.split("=", 1)[1].split(";", 1)[0]
    assert cookie.startswith("finance_gmail_oauth_nonce=")
    assert "httponly" in cookie.lower() and "samesite=lax" in cookie.lower()
    assert "Path=/auth/google/finance/callback" in cookie
    assert "secure" in cookie.lower()  # the redirect URI above is https
    assert gmail_service.verify_oauth_state(state, nonce=nonce) == user_id
    with pytest.raises(ValueError):
        gmail_service.verify_oauth_state(state, nonce="someone-elses-browser")
    with pytest.raises(ValueError):
        gmail_service.verify_oauth_state(state, nonce="")


async def test_routes_require_authentication(client):
    assert (await client.get("/api/finance/gmail/connection")).status_code == 401
    assert (await client.get("/api/finance/gmail/connect")).status_code == 401
    assert (await client.delete("/api/finance/gmail/connection")).status_code == 401
    # No parallel "sync now" control: the scheduler and connect-kick cover it.
    assert (await client.post("/api/finance/gmail/sync")).status_code in (404, 405)


async def test_disconnect_route_is_204_and_idempotent(client, db, auth):
    headers, user_id = auth
    await _connection(db, user_id)

    first = await client.delete("/api/finance/gmail/connection", headers=headers)
    second = await client.delete("/api/finance/gmail/connection", headers=headers)
    assert first.status_code == 204 and second.status_code == 204
    assert await gmail_service.get_connection(db, user_id) is None


async def test_callback_connects_and_redirects_to_money(client, db, sample_user, monkeypatch):
    _patch_oauth(monkeypatch)
    runner = AsyncMock()
    monkeypatch.setattr(gmail_service, "run_user_sync", runner)
    state = gmail_service.make_oauth_state(sample_user.id, "nonce-1")
    client.cookies.set("finance_gmail_oauth_nonce", "nonce-1")

    response = await client.get(
        "/auth/google/finance/callback",
        params={"code": "abc", "state": state, "next": "https://evil.example"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == "/money?gmail=connected"
    assert await gmail_service.get_connection(db, sample_user.id) is not None
    runner.assert_awaited_once_with(sample_user.id)  # the backfill starts at once


async def test_callback_requires_the_browser_nonce_cookie(client, db, sample_user, monkeypatch):
    _patch_oauth(monkeypatch)
    state = gmail_service.make_oauth_state(sample_user.id, "nonce-1")
    params = {"code": "abc", "state": state}

    no_cookie = await client.get(
        "/auth/google/finance/callback", params=params, follow_redirects=False
    )
    client.cookies.set("finance_gmail_oauth_nonce", "attacker-nonce")
    wrong_cookie = await client.get(
        "/auth/google/finance/callback", params=params, follow_redirects=False
    )

    assert no_cookie.headers["location"] == "/money?gmail=error"
    assert wrong_cookie.headers["location"] == "/money?gmail=error"
    assert await gmail_service.get_connection(db, sample_user.id) is None


async def test_oauth_state_is_not_a_valid_api_bearer_token(client, sample_user):
    from app.core.auth.service import decode_token
    from app.domains.gcal import service as gcal_service

    for state in (
        gmail_service.make_oauth_state(sample_user.id, "n"),
        gcal_service.make_oauth_state(sample_user.id),
    ):
        assert decode_token(state) is None
        response = await client.get(
            "/api/finance/gmail/connection", headers={"Authorization": f"Bearer {state}"}
        )
        assert response.status_code == 401
    # and each flow still accepts its own state
    assert gcal_service.verify_oauth_state(gcal_service.make_oauth_state("u1")) == "u1"
    with pytest.raises(ValueError):
        gcal_service.verify_oauth_state(gmail_service.make_oauth_state("u1"))
    with pytest.raises(ValueError):
        gmail_service.verify_oauth_state(gcal_service.make_oauth_state("u1"))


async def test_reconnecting_a_different_mailbox_restarts_the_backfill(db, sample_user, monkeypatch):
    connection = await _connection(
        db,
        sample_user.id,
        status="reauth_required",
        history_id="777",
        history_synced_at=datetime(2026, 11, 1),
        backfill_state="done",
        backfill_window_start=date(2026, 1, 1),
        backfill_page_token="tok",
        backfill_imported=42,
        rescan_from=date(2026, 10, 1),
        backfill_extend_before=date(2026, 5, 16),
        last_synced_at=datetime(2026, 11, 1),
    )
    _patch_oauth(monkeypatch, email="someone.else@example.com")

    again = await gmail_service.connect(db, sample_user.id, "auth-code")

    assert again.id == connection.id and again.email == "someone.else@example.com"
    assert again.history_id is None and again.history_synced_at is None
    assert again.backfill_page_token is None and again.rescan_from is None
    assert again.backfill_state == "running" and again.backfill_imported == 0
    assert again.last_synced_at is None
    assert (datetime.now(UTC).date() - again.backfill_window_start).days in range(180, 187)
    assert again.backfill_extend_before is None  # an in-flight extension is dropped


async def test_callback_failures_redirect_quietly_and_ignore_next(
    client, db, sample_user, monkeypatch
):
    state = gmail_service.make_oauth_state(sample_user.id, "nonce-1")
    client.cookies.set("finance_gmail_oauth_nonce", "nonce-1")
    cases = [
        {"error": "access_denied", "state": state},
        {"state": state},  # no code
        {"code": "abc", "state": "garbage"},
        {"code": "abc"},  # no state
    ]
    for params in cases:
        response = await client.get(
            "/auth/google/finance/callback",
            params={**params, "next": "https://evil.example"},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["location"] == "/money?gmail=error"

    def exchange_fails(code):
        raise RuntimeError("boom")

    monkeypatch.setattr(gmail_client, "exchange_code", exchange_fails)
    response = await client.get(
        "/auth/google/finance/callback",
        params={"code": "abc", "state": state},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/money?gmail=error"
    assert await gmail_service.get_connection(db, sample_user.id) is None


async def test_callback_redirects_to_the_spa_origin_when_configured(
    client, sample_user, monkeypatch
):
    monkeypatch.setattr(settings, "frontend_origin", "http://localhost:5173/")
    response = await client.get(
        "/auth/google/finance/callback", params={"error": "x"}, follow_redirects=False
    )
    assert response.headers["location"] == "http://localhost:5173/money?gmail=error"
