"""Service-layer tests for app.domains.gcal.service (D-22 boundary)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.domains.gcal import client as gcal_client
from app.domains.gcal import service
from app.domains.gcal.crypto import decrypt_refresh_token
from app.domains.gcal.models import GCalCalendar, GCalConnection

# --- shared fixtures --------------------------------------------------------


@pytest.fixture(autouse=True)
def _stable_jwt_secret(monkeypatch):
    from app.config import settings
    from app.domains.gcal import crypto

    monkeypatch.setattr(
        settings,
        "jwt_secret",
        "test-jwt-secret-for-gcal-service-tests-must-be-long-enough",
    )
    crypto._gcal_fernet.cache_clear()
    yield
    crypto._gcal_fernet.cache_clear()


def _make_creds(refresh_token: str = "1//abc-refresh") -> SimpleNamespace:
    """A minimal stand-in for google.oauth2.credentials.Credentials."""
    return SimpleNamespace(refresh_token=refresh_token, token=None)


# --- Test 1: connect happy path --------------------------------------------


@pytest.mark.asyncio
async def test_connect_persists_encrypted_refresh_and_default_selection(
    db, sample_user, mock_gcal_client
):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {
            "id": "alex@example.com",
            "summary": "alex@example.com",
            "primary": True,
            "accessRole": "owner",
            "backgroundColor": "#0d3691",
        },
        {
            "id": "holidays@import",
            "summary": "Holidays in India",
            "primary": False,
            "accessRole": "reader",
        },
    ]
    conn = await service.connect(db, sample_user.id, code="4/0fake")

    assert conn.status == "active"
    assert conn.email == "alex@example.com"
    assert conn.last_refreshed_at is not None
    # Connect persists the connect-time timestamp; downstream code expects it.
    assert (datetime.now(UTC).replace(tzinfo=None) - conn.last_refreshed_at) < timedelta(seconds=10)
    assert decrypt_refresh_token(conn.refresh_token_encrypted) == "1//abc"

    cals = (
        (await db.execute(select(GCalCalendar).where(GCalCalendar.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    selection = {c.google_calendar_id: c.selected for c in cals}
    assert selection == {
        "alex@example.com": True,  # primary owner -> default-on
        "holidays@import": False,  # reader -> default-off
    }


# --- Test 2: disconnect ----------------------------------------------------


@pytest.mark.asyncio
async def test_disconnect_removes_connection_and_calendars(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake")
    await service.disconnect(db, sample_user.id)

    assert (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one_or_none() is None
    cals = (
        (await db.execute(select(GCalCalendar).where(GCalCalendar.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert list(cals) == []


# --- Test 3: list_events_for_day cancelled filter (GCAL-06) ----------------


@pytest.mark.asyncio
async def test_list_events_filters_cancelled(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake")

    mock_gcal_client.list_events_in_range.return_value = [
        {
            "id": "ev1",
            "summary": "OK",
            "status": "confirmed",
            "start": {"dateTime": "2026-05-22T09:00:00+00:00"},
            "end": {"dateTime": "2026-05-22T10:00:00+00:00"},
        },
        {
            "id": "ev2",
            "summary": "Bad",
            "status": "cancelled",
            "start": {"dateTime": "2026-05-22T11:00:00+00:00"},
            "end": {"dateTime": "2026-05-22T12:00:00+00:00"},
        },
    ]
    out = await service.list_events_for_day(db, sample_user.id, date(2026, 5, 22))
    assert [e["id"] for e in out] == ["ev1"]


# --- Test 4: list_events_for_day all-day (GCAL-07) -------------------------


@pytest.mark.asyncio
async def test_list_events_all_day(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake")

    mock_gcal_client.list_events_in_range.return_value = [
        {
            "id": "h1",
            "summary": "Holiday",
            "status": "confirmed",
            "start": {"date": "2026-05-22"},
            "end": {"date": "2026-05-23"},
        }
    ]
    out = await service.list_events_for_day(db, sample_user.id, date(2026, 5, 22))
    assert len(out) == 1
    assert out[0]["all_day"] is True
    assert out[0]["start_dt"] == date(2026, 5, 22)


# --- Test 5: RefreshError flips status (GCAL-04) ---------------------------


@pytest.mark.asyncio
async def test_refresh_error_flips_status_to_reauth_required(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake")

    mock_gcal_client.list_events_in_range.side_effect = gcal_client.GCalReauthRequired(
        "invalid_grant"
    )
    out = await service.list_events_for_day(db, sample_user.id, date(2026, 5, 22))
    assert out == []

    refreshed = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    assert refreshed.status == "reauth_required"
    assert refreshed.last_error == "invalid_grant"


# --- Test 6: empty list NEVER conflated with reauth (D-21) ----------------


@pytest.mark.asyncio
async def test_empty_events_keeps_status_active(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake")

    mock_gcal_client.list_events_in_range.return_value = []
    out = await service.list_events_for_day(db, sample_user.id, date(2026, 5, 22))
    assert out == []

    refreshed = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    assert refreshed.status == "active"
    assert refreshed.last_error is None


# --- Test 7: get_connection_status disconnected ----------------------------


@pytest.mark.asyncio
async def test_get_connection_status_disconnected(db, sample_user):
    payload = await service.get_connection_status(db, sample_user.id)
    assert payload["status"] == "disconnected"
    assert payload["email"] is None
    assert payload["connected_at"] is None
    assert payload["last_pinged_at"] is None


# --- Test 8: OAuth state CSRF helpers --------------------------------------


def test_oauth_state_roundtrip_returns_user_id():
    state = service.make_oauth_state("user-abc")
    assert service.verify_oauth_state(state) == "user-abc"


def test_oauth_state_tampered_signature_rejected():
    state = service.make_oauth_state("user-abc")
    tampered = state[:-2] + ("AA" if state[-2:] != "AA" else "BB")
    with pytest.raises(ValueError):
        service.verify_oauth_state(tampered)


def test_oauth_state_expired_rejected(monkeypatch):
    import jwt

    from app.config import settings

    expired = jwt.encode(
        {
            "sub": "u",
            "purpose": "gcal_oauth_state",
            "exp": datetime.now(UTC) - timedelta(seconds=10),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        service.verify_oauth_state(expired)


def test_oauth_state_wrong_purpose_rejected():
    import jwt

    from app.config import settings

    wrong = jwt.encode(
        {
            "sub": "u",
            "purpose": "something_else",
            "exp": datetime.now(UTC) + timedelta(minutes=1),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(ValueError):
        service.verify_oauth_state(wrong)


# --- Test 12: set_selected_calendars ---------------------------------------


@pytest.mark.asyncio
async def test_set_selected_calendars_toggles_in_and_out(db, sample_user, mock_gcal_client):
    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "alex@example.com", "summary": "p", "primary": True, "accessRole": "owner"},
        {"id": "work@example.com", "summary": "Work", "accessRole": "writer"},
        {"id": "h@import", "summary": "Holidays", "accessRole": "reader"},
    ]
    await service.connect(db, sample_user.id, code="4/0fake")

    await service.set_selected_calendars(db, sample_user.id, ["alex@example.com", "h@import"])
    rows = (
        (await db.execute(select(GCalCalendar).where(GCalCalendar.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    selection = {c.google_calendar_id: c.selected for c in rows}
    assert selection == {
        "alex@example.com": True,
        "h@import": True,
        "work@example.com": False,
    }


# --- Test 13: ping_all_connections -----------------------------------------


@pytest.mark.asyncio
async def test_ping_all_connections_updates_status_and_pinged(db, sample_user, mock_gcal_client):
    # Two users, two active connections.
    from app.core.models import User

    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()

    mock_gcal_client.exchange_code.return_value = _make_creds("1//abc")
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "p", "primary": True, "accessRole": "owner"}
    ]
    await service.connect(db, sample_user.id, code="4/0fake1")
    await service.connect(db, other.id, code="4/0fake2")

    # First user errors out; second returns empty.
    sample_id = sample_user.id

    def _events_side_effect(svc, calendar_id, start_utc, end_utc):
        # Use the user_id encoded into the test order: list_events_for_day reads
        # a connection by user_id internally, but here we route on call-count.
        if not _events_side_effect.first_called:
            _events_side_effect.first_called = True
            raise gcal_client.GCalReauthRequired("invalid_grant")
        return []

    _events_side_effect.first_called = False
    mock_gcal_client.list_events_in_range.side_effect = _events_side_effect

    await service.ping_all_connections(db)

    rows = (
        (await db.execute(select(GCalConnection).order_by(GCalConnection.connected_at)))
        .scalars()
        .all()
    )
    statuses = {r.user_id: r.status for r in rows}
    pinged = {r.user_id: r.last_pinged_at for r in rows}

    # The first connection processed flipped to reauth_required;
    # the second stayed active.
    assert statuses[sample_id] == "reauth_required"
    assert statuses[other.id] == "active"
    # Both have last_pinged_at populated.
    assert pinged[sample_id] is not None
    assert pinged[other.id] is not None
