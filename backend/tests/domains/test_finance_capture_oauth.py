"""Gmail connection lifecycle, crypto and reauth (#330).

OAuth exchange and the Gmail profile read are patched at the ``mail_client``
boundary, so the suite never touches Google. The tests pin: the refresh token is
encrypted at rest, the connection is separate from Calendar, reauth is a status
transition, and disconnect purges credentials + raw evidence while keeping the
canonical ledger.
"""

from datetime import UTC, datetime

import jwt
import pytest
from sqlalchemy import select

from app.config import settings
from app.core.effects import begin_effects, drain_effects
from app.domains.finance import service as finance_service
from app.domains.finance.capture import mail_client, pipeline, service
from app.domains.finance.capture.crypto import (
    decrypt_body,
    decrypt_secret,
    encrypt_body,
    encrypt_secret,
)
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceImportCursor,
    FinanceMailConnection,
    FinanceSourceRecord,
)
from tests.domains import finance_capture_fixtures as fixtures


class _FakeCreds:
    refresh_token = "refresh-token-1"  # noqa: S105  # pragma: allowlist secret


def _patch_oauth(monkeypatch, *, email="money@example.com", refresh_token="refresh-token-1"):
    class Creds:
        pass

    creds = Creds()
    creds.refresh_token = refresh_token
    monkeypatch.setattr(mail_client, "exchange_code", lambda code: creds)
    monkeypatch.setattr(mail_client, "fetch_account_email", lambda credentials: email)


async def _connection(db, user_id, *, token="refresh-token-1", status="active"):
    connection = FinanceMailConnection(
        user_id=user_id,
        email="money@example.com",
        refresh_token_encrypted=encrypt_secret(token),
        scopes=" ".join(mail_client.GMAIL_SCOPES),
        label=service.CAPTURE_LABEL,
        status=status,
        connected_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(connection)
    await db.flush()
    return connection


async def _source(db, user_id, message_id="m1") -> FinanceSourceRecord:
    source = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id=message_id,
        sender="HDFC Bank <alerts@hdfcbank.net>",
        subject="Transaction alert",
        received_at=datetime(2026, 10, 26, 14, 0),
        raw_body_encrypted=encrypt_body("raw alert body"),
        parser_version="1",
    )
    db.add(source)
    await db.flush()
    return source


def test_capture_crypto_roundtrips_secret_and_body():
    encrypted_secret = encrypt_secret("refresh-token-1")
    assert encrypted_secret != b"refresh-token-1"
    assert decrypt_secret(encrypted_secret) == "refresh-token-1"

    encrypted_body = encrypt_body("Rs 6,000 spent on card ending 2210")
    assert decrypt_body(encrypted_body) == "Rs 6,000 spent on card ending 2210"
    assert b"Rs 6,000" not in encrypted_body


def test_oauth_state_roundtrip_and_rejections():
    state = service.make_oauth_state("user-1")
    assert service.verify_oauth_state(state) == "user-1"
    with pytest.raises(ValueError):
        service.verify_oauth_state("not-a-token")
    wrong_purpose = jwt.encode(
        {
            "sub": "user-1",
            "purpose": "gcal_oauth_state",
            "exp": datetime.now(UTC) + service.OAUTH_STATE_TTL,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        service.verify_oauth_state(wrong_purpose)


async def test_connect_persists_an_encrypted_finance_only_connection(db, sample_user, monkeypatch):
    _patch_oauth(monkeypatch)
    begin_effects()
    connection = await service.connect(db, sample_user.id, "auth-code")
    effects = drain_effects()

    assert "finance" in effects
    assert connection.status == "active"
    assert connection.email == "money@example.com"
    assert connection.label == service.CAPTURE_LABEL
    assert connection.scopes == mail_client.GMAIL_SCOPES[0]
    assert decrypt_secret(connection.refresh_token_encrypted) == "refresh-token-1"
    stored = await service.get_connection(db, sample_user.id)
    assert stored is not None and stored.id == connection.id


async def test_reconnect_replaces_the_credential_and_purges_old_evidence(
    db, sample_user, monkeypatch
):
    _patch_oauth(monkeypatch)
    first = await service.connect(db, sample_user.id, "auth-code")
    source = await _source(db, sample_user.id)
    candidate = FinanceCaptureCandidate(
        user_id=sample_user.id,
        source="gmail",
        source_record_id=source.id,
        status="staged",
        kind="expense",
        amount_minor=90_000,
    )
    db.add(candidate)
    await db.flush()

    _patch_oauth(monkeypatch, refresh_token="refresh-token-2")
    second = await service.connect(db, sample_user.id, "auth-code")

    assert second.id != first.id
    assert decrypt_secret(second.refresh_token_encrypted) == "refresh-token-2"
    assert (
        await db.execute(
            select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == sample_user.id)
        )
    ).scalar_one_or_none() is None
    assert (
        await db.execute(
            select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == sample_user.id)
        )
    ).scalar_one_or_none() is None


async def test_reauth_and_label_failures_are_status_transitions(db, sample_user):
    connection = await _connection(db, sample_user.id)

    def _refresh_fails(token, label, watermark):  # noqa: ARG001
        raise mail_client.GmailReauthRequired("invalid_grant")

    report = await service.sync_user(db, sample_user.id, fetcher=_refresh_fails)
    assert report.status == "reauth_required"
    refreshed = await db.get(FinanceMailConnection, connection.id)
    assert refreshed is not None
    assert refreshed.status == "reauth_required"
    assert "invalid_grant" in (refreshed.last_sync_error or "")

    # A re-consent replaces the grant and makes the connection active again;
    # the next sync can then surface a missing-label setup error.
    refreshed.status = "active"
    await db.flush()

    def _label_missing(token, label, watermark):  # noqa: ARG001
        raise mail_client.GmailLabelMissingError("label not found")

    report = await service.sync_user(db, sample_user.id, fetcher=_label_missing)
    assert report.status == "setup_required"
    cursor = (
        await db.execute(
            select(FinanceImportCursor).where(FinanceImportCursor.user_id == sample_user.id)
        )
    ).scalar_one()
    assert "label not found" in (cursor.last_error or "")


async def test_disconnect_purges_capture_state_but_keeps_the_ledger(db, sample_user, monkeypatch):
    _patch_oauth(monkeypatch)
    await finance_service.list_heads(db, sample_user.id)
    await finance_service.create_account(
        db,
        sample_user.id,
        {"name": "Infinia", "kind": "credit_card", "last4": "2210", "balance_minor": 0},
    )
    await service.connect(db, sample_user.id, "auth-code")
    outcome = await pipeline.ingest_email(db, sample_user.id, fixtures.HDFC_CARD_SPEND)
    assert outcome.status == "auto_posted"
    transaction_id = outcome.transaction_id

    await service.disconnect(db, sample_user.id)

    assert await service.get_connection(db, sample_user.id) is None
    assert (
        await db.execute(
            select(FinanceSourceRecord).where(FinanceSourceRecord.user_id == sample_user.id)
        )
    ).scalar_one_or_none() is None
    assert (
        await db.execute(
            select(FinanceCaptureCandidate).where(FinanceCaptureCandidate.user_id == sample_user.id)
        )
    ).scalar_one_or_none() is None
    assert (
        await db.execute(
            select(FinanceImportCursor).where(FinanceImportCursor.user_id == sample_user.id)
        )
    ).scalar_one_or_none() is None
    transaction = await finance_service.get_transaction(db, sample_user.id, transaction_id)
    assert transaction is not None  # the canonical ledger row the owner reviewed stays


async def test_status_surface_reports_disconnected_active_and_reauth(db, sample_user):
    disconnected = await service.get_status(db, sample_user.id)
    assert disconnected.status == "disconnected"
    assert disconnected.setup_hint is not None

    connection = await _connection(db, sample_user.id)
    active = await service.get_status(db, sample_user.id)
    assert active.status == "active"
    assert active.email == "money@example.com"
    assert active.last_synced_at is None
    assert "filter" in (active.setup_hint or "")

    connection.status = "reauth_required"
    connection.last_sync_error = "invalid_grant"
    await db.flush()
    reauth = await service.get_status(db, sample_user.id)
    assert reauth.status == "reauth_required"
    assert reauth.last_error == "invalid_grant"


def test_finance_redirect_uri_never_falls_back_to_the_calendar_callback():
    from app.config import Settings

    settings = Settings(google_oauth_redirect_uri="https://jarvis.local/wrong-callback")
    with pytest.raises(ValueError, match="GOOGLE_FINANCE_OAUTH_REDIRECT_URI"):
        _ = settings.finance_google_redirect_uri

    explicit = Settings(
        google_oauth_redirect_uri="https://jarvis.local/auth/google/callback",
        google_finance_oauth_redirect_uri="https://jarvis.local/auth/google/finance/callback",
    )
    assert explicit.finance_google_redirect_uri.endswith("/auth/google/finance/callback")
