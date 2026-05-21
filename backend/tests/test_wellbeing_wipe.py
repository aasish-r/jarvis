"""Tests for wipe_user_data() service and POST /api/wellbeing/wipe."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingDevice,
    WellbeingEvent,
    WellbeingLinkToken,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.service import wipe_user_data


async def _seed_user_data(db, user_id: str) -> str:
    """Seed all 5 wellbeing tables for a user. Returns device_id."""
    device = WellbeingDevice(user_id=user_id, name="Lap", token_hash="HASH")
    db.add(device)
    await db.flush()
    db.add(
        WellbeingTrackedDomain(
            user_id=user_id,
            domain="x.com",
            category="social",
            enabled=True,
            capture_titles=True,
        )
    )
    db.add(
        WellbeingLinkToken(
            user_id=user_id,
            code=f"CODE-{user_id[:6]}",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    db.add(
        WellbeingEvent(
            user_id=user_id,
            device_id=device.id,
            event_type="tab_focused",
            domain="x.com",
            occurred_at=datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC),
        )
    )
    db.add(
        WellbeingDailyRollup(
            user_id=user_id,
            date=date(2026, 5, 20),
            domain="x.com",
            category="social",
            opens_count=1,
            active_seconds=60,
            scroll_burst_count=0,
        )
    )
    await db.flush()
    return device.id


@pytest.mark.asyncio
async def test_wipe_clears_all_five_tables(db, sample_user):
    await _seed_user_data(db, sample_user.id)

    counts = await wipe_user_data(db, sample_user.id)
    assert counts == {
        "events": 1,
        "rollups": 1,
        "tracked_domains": 1,
        "link_tokens": 1,
        "devices": 1,
    }

    # Confirm cascade — every table empty for this user.
    for model in (
        WellbeingEvent,
        WellbeingDailyRollup,
        WellbeingTrackedDomain,
        WellbeingLinkToken,
        WellbeingDevice,
    ):
        rows = (
            (await db.execute(select(model).where(model.user_id == sample_user.id))).scalars().all()
        )
        assert rows == [], f"{model.__tablename__} not wiped"


@pytest.mark.asyncio
async def test_wipe_does_not_touch_other_users(db, sample_user):
    other = User(email="other@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    await _seed_user_data(db, sample_user.id)
    other_device_id = await _seed_user_data(db, other.id)

    await wipe_user_data(db, sample_user.id)

    # Other user's rows are untouched.
    other_devices = (
        (await db.execute(select(WellbeingDevice).where(WellbeingDevice.user_id == other.id)))
        .scalars()
        .all()
    )
    assert len(other_devices) == 1
    assert other_devices[0].id == other_device_id

    other_events = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == other.id)))
        .scalars()
        .all()
    )
    assert len(other_events) == 1

    other_rollups = (
        (
            await db.execute(
                select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == other.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(other_rollups) == 1

    other_tracked = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == other.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(other_tracked) == 1

    other_links = (
        (await db.execute(select(WellbeingLinkToken).where(WellbeingLinkToken.user_id == other.id)))
        .scalars()
        .all()
    )
    assert len(other_links) == 1


@pytest.mark.asyncio
async def test_wipe_endpoint_requires_jwt(client):
    res = await client.post("/api/wellbeing/wipe")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_wipe_endpoint_returns_counts(client, db):
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "wipe@e.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Wipe",
        },
    )
    token = reg.json()["token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    await _seed_user_data(db, user_id)

    res = await client.post("/api/wellbeing/wipe", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "deleted": {
            "events": 1,
            "rollups": 1,
            "tracked_domains": 1,
            "link_tokens": 1,
            "devices": 1,
        }
    }


@pytest.mark.asyncio
async def test_wipe_idempotent_on_empty(db, sample_user):
    counts = await wipe_user_data(db, sample_user.id)
    assert counts == {
        "events": 0,
        "rollups": 0,
        "tracked_domains": 0,
        "link_tokens": 0,
        "devices": 0,
    }
