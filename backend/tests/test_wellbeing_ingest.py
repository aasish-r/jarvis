"""Tests for /api/wellbeing/events ingest path: allowlist, capture_titles, auth."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.domains.wellbeing.ingest import ingest_events
from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingEvent,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.schemas import IngestEvent

_TEST_TOKEN_HASH = "FAKE_HASH_FOR_TESTS"


@pytest.mark.asyncio
async def test_ingest_dates_touched_are_user_local(db, sample_user):
    """UTC+05:30 regression (#168): dates_touched feeds the local-date rollup API.

    An instant at 18:30 UTC is 00:00 IST on the next local day, so the touched
    rollup date must be 2026-01-16, not the UTC date 2026-01-15.
    """
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    device = WellbeingDevice(user_id=sample_user.id, name="Lap", token_hash=_TEST_TOKEN_HASH)
    db.add(device)
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id,
            domain="x.com",
            category="social",
            enabled=True,
        )
    )
    await db.flush()

    counts, dates_touched = await ingest_events(
        db,
        device,
        [
            IngestEvent(
                event_type="tab_focused",
                domain="x.com",
                occurred_at=datetime(2026, 1, 15, 18, 30, tzinfo=UTC),
            )
        ],
    )

    assert counts == {"accepted": 1, "skipped": 0}
    assert dates_touched == {date(2026, 1, 16)}


async def _connected_device(client):
    """Register a user, generate a link code, exchange, return (jwt, raw_token, user_id, device_id)."""
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "ing@e.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Ing",
        },
    )
    jwt_token = reg.json()["token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {jwt_token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post(
            "/api/wellbeing/exchange",
            json={"code": code, "device_name": "Lap"},
        )
    ).json()
    return jwt_token, exch["token"], user_id, exch["device_id"]


def _ev(event_type: str, domain: str, **kw):
    occurred_at = kw.pop("occurred_at", datetime.now(UTC).isoformat())
    return {
        "event_type": event_type,
        "domain": domain,
        "occurred_at": occurred_at,
        **kw,
    }


@pytest.mark.asyncio
async def test_ingest_happy_path_writes_events(client, db):
    _jwt, raw_token, user_id, _device_id = await _connected_device(client)

    payload = {
        "events": [
            _ev("tab_focused", "x.com", title="Home / X"),
            _ev("scroll_burst", "x.com", data={"distance_px": 4200}),
            _ev("tab_blurred", "x.com"),
        ]
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202
    body = res.json()
    assert body == {"accepted": 3, "skipped": 0}

    rows = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(rows) == 3
    assert {r.event_type for r in rows} == {"tab_focused", "scroll_burst", "tab_blurred"}


@pytest.mark.asyncio
async def test_ingest_filters_off_allowlist(client, db):
    _jwt, raw_token, user_id, _ = await _connected_device(client)
    payload = {
        "events": [
            _ev("tab_focused", "x.com"),
            _ev("tab_focused", "evil-tracker.example"),  # not seeded
            _ev("tab_focused", "fakebank.example"),
        ]
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202
    assert res.json() == {"accepted": 1, "skipped": 2}
    rows = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id)))
        .scalars()
        .all()
    )
    assert {r.domain for r in rows} == {"x.com"}


@pytest.mark.asyncio
async def test_ingest_disabled_domain_is_skipped(client, db):
    jwt_token, raw_token, user_id, _ = await _connected_device(client)
    headers = {"Authorization": f"Bearer {jwt_token}"}
    # Disable reddit.com via the JWT endpoint
    await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"domain": "reddit.com", "enabled": False},
    )
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"events": [_ev("tab_focused", "reddit.com")]},
    )
    assert res.json()["accepted"] == 0
    assert res.json()["skipped"] == 1


@pytest.mark.asyncio
async def test_ingest_capture_titles_false_drops_title(client, db):
    jwt_token, raw_token, user_id, _ = await _connected_device(client)
    headers = {"Authorization": f"Bearer {jwt_token}"}
    await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"domain": "x.com", "capture_titles": False},
    )
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"events": [_ev("tab_focused", "x.com", title="Sensitive Subject")]},
    )
    assert res.json()["accepted"] == 1
    row = (
        await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id))
    ).scalar_one()
    assert row.title is None


@pytest.mark.asyncio
async def test_ingest_invalid_event_type_skipped(client):
    _jwt, raw_token, _user, _device = await _connected_device(client)
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={
            "events": [
                _ev("not_a_real_event", "x.com"),
                _ev("tab_focused", "x.com"),
            ]
        },
    )
    assert res.json() == {"accepted": 1, "skipped": 1}


@pytest.mark.asyncio
async def test_ingest_normalizes_www_prefix(client, db):
    _jwt, raw_token, user_id, _ = await _connected_device(client)
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"events": [_ev("tab_focused", "www.x.com")]},
    )
    assert res.json()["accepted"] == 1
    row = (
        await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id))
    ).scalar_one()
    assert row.domain == "x.com"


@pytest.mark.asyncio
async def test_ingest_rejects_missing_token(client):
    res = await client.post(
        "/api/wellbeing/events",
        json={"events": [_ev("tab_focused", "x.com")]},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_ingest_rejects_revoked_device(client):
    jwt_token, raw_token, _user_id, device_id = await _connected_device(client)
    await client.delete(
        f"/api/wellbeing/devices/{device_id}",
        headers={"Authorization": f"Bearer {jwt_token}"},
    )
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"events": [_ev("tab_focused", "x.com")]},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_ingest_updates_last_seen_at(client, db):
    _jwt, raw_token, _user_id, device_id = await _connected_device(client)
    await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json={"events": [_ev("tab_focused", "x.com")]},
    )
    from app.domains.wellbeing.models import WellbeingDevice

    row = (
        await db.execute(select(WellbeingDevice).where(WellbeingDevice.id == device_id))
    ).scalar_one()
    assert row.last_seen_at is not None


@pytest.mark.asyncio
async def test_domains_endpoint_upsert_and_delete(client, db):
    jwt_token, _raw_token, user_id, _ = await _connected_device(client)
    headers = {"Authorization": f"Bearer {jwt_token}"}

    # Add new domain
    res = await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"domain": "ProductHunt.com", "category": "professional"},
    )
    assert res.status_code == 200
    assert res.json()["domain"] == "producthunt.com"
    assert res.json()["category"] == "professional"

    # Update existing
    res = await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"domain": "producthunt.com", "enabled": False},
    )
    assert res.json()["enabled"] is False

    # Delete
    res = await client.delete("/api/wellbeing/domains/producthunt.com", headers=headers)
    assert res.status_code == 204
    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(
                    WellbeingTrackedDomain.user_id == user_id,
                    WellbeingTrackedDomain.domain == "producthunt.com",
                )
            )
        )
        .scalars()
        .all()
    )
    assert rows == []
