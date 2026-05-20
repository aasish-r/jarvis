"""Tests for wellbeing pairing-code linking and device-token issuance."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domains.wellbeing.classifier import SEED_DOMAINS
from app.domains.wellbeing.linking import exchange_code, generate_link_code
from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingLinkToken,
    WellbeingTrackedDomain,
)


async def _register(client, email="link@e.com"):
    reg = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "secret123", "name": "Link"},  # pragma: allowlist secret
    )
    return reg.json()["token"], reg.json()["user"]["id"]


@pytest.mark.asyncio
async def test_generate_link_code_returns_six_alphanum(db, sample_user):
    link = await generate_link_code(db, sample_user.id)
    assert len(link.code) == 6
    assert link.code.isalnum()
    expires_at = link.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    assert expires_at > datetime.now(UTC) - timedelta(seconds=1)


@pytest.mark.asyncio
async def test_generate_link_code_clears_prior_unconsumed(db, sample_user):
    first = await generate_link_code(db, sample_user.id)
    second = await generate_link_code(db, sample_user.id)
    assert first.code != second.code
    rows = (
        (
            await db.execute(
                select(WellbeingLinkToken).where(WellbeingLinkToken.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    # Only the second remains; first was deleted because it was unconsumed.
    assert len(rows) == 1
    assert rows[0].code == second.code


@pytest.mark.asyncio
async def test_exchange_code_issues_device_and_seeds_domains(db, sample_user):
    link = await generate_link_code(db, sample_user.id)
    result = await exchange_code(db, link.code, "Chrome on Mac")
    assert result is not None
    device, raw_token = result
    assert device.user_id == sample_user.id
    assert device.name == "Chrome on Mac"
    assert raw_token.startswith(f"{device.id}.")
    # Seeded allowlist
    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(
                    WellbeingTrackedDomain.user_id == sample_user.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert {r.domain for r in rows} == set(SEED_DOMAINS)


@pytest.mark.asyncio
async def test_exchange_code_one_time_use(db, sample_user):
    link = await generate_link_code(db, sample_user.id)
    first = await exchange_code(db, link.code, "Device A")
    assert first is not None
    second = await exchange_code(db, link.code, "Device B")
    assert second is None  # already consumed


@pytest.mark.asyncio
async def test_exchange_code_unknown_returns_none(db):
    result = await exchange_code(db, "ZZZZZZ", "Anything")
    assert result is None


@pytest.mark.asyncio
async def test_exchange_code_expired_returns_none(db, sample_user):
    link = await generate_link_code(db, sample_user.id)
    link.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.flush()
    result = await exchange_code(db, link.code, "Late")
    assert result is None


@pytest.mark.asyncio
async def test_exchange_code_does_not_reseed_if_user_has_domains(db, sample_user):
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id,
            domain="example.com",
            category="other",
            enabled=True,
            capture_titles=True,
        )
    )
    await db.flush()
    link = await generate_link_code(db, sample_user.id)
    await exchange_code(db, link.code, "Existing user")
    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(
                    WellbeingTrackedDomain.user_id == sample_user.id
                )
            )
        )
        .scalars()
        .all()
    )
    # Untouched: only the pre-existing example.com row.
    assert {r.domain for r in rows} == {"example.com"}


# --- Endpoint-level happy paths ---


@pytest.mark.asyncio
async def test_link_endpoint_requires_jwt(client):
    res = await client.post("/api/wellbeing/link")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_link_then_exchange_then_use_device(client):
    token, _user_id = await _register(client)
    headers = {"Authorization": f"Bearer {token}"}

    link_res = await client.post("/api/wellbeing/link", headers=headers)
    assert link_res.status_code == 200
    code = link_res.json()["code"]

    exch = await client.post(
        "/api/wellbeing/exchange",
        json={"code": code, "device_name": "Chrome on Mac"},
    )
    assert exch.status_code == 200
    body = exch.json()
    assert body["device_id"]
    raw_token = body["token"]
    assert raw_token.startswith(f"{body['device_id']}.")

    # Use device token to fetch config
    cfg_res = await client.get(
        "/api/wellbeing/config",
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert "x.com" in cfg["tracked_domains"]
    assert cfg["flush_interval_seconds"] == 900


@pytest.mark.asyncio
async def test_exchange_invalid_code_returns_410(client):
    res = await client.post(
        "/api/wellbeing/exchange",
        json={"code": "ZZZZZZ", "device_name": "X"},
    )
    assert res.status_code == 410


@pytest.mark.asyncio
async def test_devices_list_and_revoke(client, db):
    token, user_id = await _register(client)
    headers = {"Authorization": f"Bearer {token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post("/api/wellbeing/exchange", json={"code": code, "device_name": "Lap"})
    ).json()
    device_id = exch["device_id"]
    raw_token = exch["token"]

    listed = await client.get("/api/wellbeing/devices", headers=headers)
    assert listed.status_code == 200
    assert any(d["id"] == device_id for d in listed.json())

    rev = await client.delete(f"/api/wellbeing/devices/{device_id}", headers=headers)
    assert rev.status_code == 204

    # Revoked device cannot fetch config anymore.
    cfg_after = await client.get(
        "/api/wellbeing/config",
        headers={"Authorization": f"Bearer {raw_token}"},
    )
    assert cfg_after.status_code == 401

    # Confirm revoked_at set in DB
    row = (
        await db.execute(select(WellbeingDevice).where(WellbeingDevice.id == device_id))
    ).scalar_one()
    assert row.revoked_at is not None


@pytest.mark.asyncio
async def test_device_token_auth_rejects_garbage(client):
    res = await client.get(
        "/api/wellbeing/config",
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_device_token_auth_rejects_wrong_secret(client):
    token, _ = await _register(client)
    headers = {"Authorization": f"Bearer {token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post("/api/wellbeing/exchange", json={"code": code, "device_name": "Lap"})
    ).json()
    bad_token = f"{exch['device_id']}.FAKE_SECRET_FOR_TESTS"
    res = await client.get(
        "/api/wellbeing/config",
        headers={"Authorization": f"Bearer {bad_token}"},
    )
    assert res.status_code == 401
