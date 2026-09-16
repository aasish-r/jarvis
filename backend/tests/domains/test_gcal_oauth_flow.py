"""OAuth callback handler — state CSRF + redirect contract + Pitfall 7."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.domains.gcal import service as gcal_service

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture(autouse=True)
def _stable_jwt_secret(monkeypatch):
    from app.config import settings
    from app.domains.gcal import crypto

    monkeypatch.setattr(
        settings,
        "jwt_secret",
        "test-jwt-secret-for-gcal-oauth-flow-tests-must-be-long-enough",
    )
    # Pin frontend_origin to "" so callback redirects use host-relative URLs —
    # prod default. Dev .env may set FRONTEND_ORIGIN=http://localhost:5173 which
    # the test would otherwise inherit.
    monkeypatch.setattr(settings, "frontend_origin", "")
    crypto._gcal_fernet.cache_clear()
    yield
    crypto._gcal_fernet.cache_clear()


def _make_creds(refresh_token: str = "1//abc"):
    return SimpleNamespace(refresh_token=refresh_token, token=None)


@pytest.mark.asyncio
async def test_callback_happy_path_redirects_to_settings_connected(
    client, db, sample_user, monkeypatch
):
    # Patch the heavy lifting so the test does not hit the network.
    async def fake_connect(db, user_id, code):
        return SimpleNamespace(id="conn-1", user_id=user_id, status="active")

    monkeypatch.setattr(gcal_service, "connect", AsyncMock(side_effect=fake_connect))

    state = gcal_service.make_oauth_state(sample_user.id)
    response = await client.get(
        "/auth/google/callback",
        params={"code": "fake", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=connected"


@pytest.mark.asyncio
async def test_callback_invalid_state_redirects_with_invalid_state_reason(client, db, sample_user):
    response = await client.get(
        "/auth/google/callback",
        params={"code": "fake", "state": "totally-not-a-valid-jwt"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=error&reason=invalid_state"


@pytest.mark.asyncio
async def test_callback_ignores_next_param_pitfall_7(client, db, sample_user, monkeypatch):
    """Open-redirect defense: ?next= must NEVER influence the post-callback URL."""

    async def fake_connect(db, user_id, code):
        return SimpleNamespace(id="conn-1", user_id=user_id, status="active")

    monkeypatch.setattr(gcal_service, "connect", AsyncMock(side_effect=fake_connect))

    state = gcal_service.make_oauth_state(sample_user.id)
    response = await client.get(
        "/auth/google/callback",
        params={
            "code": "fake",
            "state": state,
            "next": "https://evil.example/phish",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=connected"
    assert "evil.example" not in response.headers["location"]


@pytest.mark.asyncio
async def test_callback_user_cancelled_redirects_with_user_cancelled(client):
    response = await client.get(
        "/auth/google/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=error&reason=user_cancelled"


@pytest.mark.asyncio
async def test_callback_missing_code_or_state_redirects_with_missing(client):
    response = await client.get(
        "/auth/google/callback",
        params={"state": "x"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=error&reason=missing"


@pytest.mark.asyncio
async def test_callback_connect_failure_redirects_with_exchange_failed(
    client, db, sample_user, monkeypatch
):
    async def fake_connect(db, user_id, code):
        raise RuntimeError("boom")

    monkeypatch.setattr(gcal_service, "connect", AsyncMock(side_effect=fake_connect))

    state = gcal_service.make_oauth_state(sample_user.id)
    response = await client.get(
        "/auth/google/callback",
        params={"code": "fake", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/settings?gcal=error&reason=exchange_failed"


@pytest.mark.asyncio
async def test_calendar_selection_declares_gcal_effect(client):
    register = await client.post(
        "/api/auth/register",
        json={"email": "gcal-effects@test.com", "password": _TEST_PASSWORD, "name": "G"},
    )
    assert register.status_code == 200, register.text
    headers = {"Authorization": f"Bearer {register.json()['token']}"}

    response = await client.put(
        "/api/gcal/calendars/selection",
        headers=headers,
        json={"calendar_ids": []},
    )
    assert response.status_code == 204, response.text
    assert response.headers.get("x-data-effects") == "gcal"
