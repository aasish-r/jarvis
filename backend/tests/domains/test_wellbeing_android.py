"""Tests for Android wellbeing ingest + rollup path.

Covers:
1. Android batch ingest (platform='android', app_focused/app_blurred events)
2. Mixed-platform batch rejection (422)
3. Android event with domain set rejection (422)
4. Invalid app_package regex rejection (422)
5. Allowlist filtering — non-tracked packages skipped
6. Rollup correctness — paired app_focused/app_blurred → correct active_seconds
7. Rollup idempotency — re-ingest same events, rollup unchanged
8. Dedup — same (device_id, event_type, app_package, occurred_at) only stored once
9. summary() returns Android app data in by_domain with platform='android'
10. Classifier returns correct category for known Android packages
11. First device pairing seeds wellbeing_tracked_domains with ANDROID_SEED_PACKAGES (kind='android')
12. Backward compatibility — existing browser payloads (no platform field) still work
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.domains.wellbeing.classifier import ANDROID_SEED_PACKAGES, classify
from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingEvent,
    WellbeingTrackedDomain,
)


async def _connected_device(client, email: str = "android@test.com"):
    """Register a user, generate a link code, exchange, return (jwt, raw_token, user_id, device_id)."""
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret123",  # pragma: allowlist secret
            "name": "AndroidUser",
        },
    )
    jwt_token = reg.json()["token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {jwt_token}"}
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post(
            "/api/wellbeing/exchange",
            json={"code": code, "device_name": "Pixel"},
        )
    ).json()
    return jwt_token, exch["token"], user_id, exch["device_id"]


def _android_ev(event_type: str, app_package: str, **kw):
    occurred_at = kw.pop("occurred_at", datetime.now(UTC).isoformat())
    return {
        "event_type": event_type,
        "app_package": app_package,
        "occurred_at": occurred_at,
        **kw,
    }


# ---------------------------------------------------------------------------
# 1. Ingest accepts Android batch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_accepts_android_batch(client, db):
    """platform='android' with app_focused/app_blurred events is accepted."""
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t1@test.com")

    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202
    body = res.json()
    assert body["accepted"] == 2
    assert body["skipped"] == 0

    rows = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(rows) == 2
    assert all(r.platform == "android" for r in rows)
    assert all(r.app_package == "com.instagram.android" for r in rows)
    assert all(r.domain is None for r in rows)
    assert {r.event_type for r in rows} == {"app_focused", "app_blurred"}


@pytest.mark.asyncio
async def test_ingest_declares_wellbeing_effect(client, db):
    """A device ingest declares the wellbeing resource for the client to reconcile."""
    _jwt, raw_token, _user_id, _device_id = await _connected_device(client, "effects@test.com")

    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202, res.text
    assert res.headers.get("x-data-effects") == "wellbeing"


# ---------------------------------------------------------------------------
# 2. Ingest rejects mixed-platform batch (422 — events have domain when platform='android')
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_rejects_mixed_platform_batch(client, db):
    """platform='android' batch with domain set on events → 422."""
    _jwt, raw_token, _user_id, _device_id = await _connected_device(client, "t2@test.com")

    payload = {
        "platform": "android",
        "events": [
            {
                "event_type": "app_focused",
                "app_package": "com.instagram.android",
                "domain": "instagram.com",  # INVALID: domain + android
                "occurred_at": "2026-05-23T10:00:00Z",
            },
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# 3. Ingest rejects Android event with domain set (422)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_rejects_android_event_with_domain_set(client, db):
    """Android platform events must NOT have domain — 422 on violation."""
    _jwt, raw_token, _user_id, _device_id = await _connected_device(client, "t3@test.com")

    payload = {
        "platform": "android",
        "events": [
            {
                "event_type": "app_focused",
                "app_package": "com.twitter.android",
                "domain": "twitter.com",
                "occurred_at": "2026-05-23T10:00:00Z",
            },
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# 4. Ingest rejects Android event with invalid app_package regex
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_rejects_invalid_app_package_regex(client, db):
    """app_package must match ^[a-zA-Z][a-zA-Z0-9_.]+$ — reject malformed."""
    _jwt, raw_token, _user_id, _device_id = await _connected_device(client, "t4@test.com")

    payload = {
        "platform": "android",
        "events": [
            {
                "event_type": "app_focused",
                "app_package": "123-invalid!pkg",
                "occurred_at": "2026-05-23T10:00:00Z",
            },
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 422


# ---------------------------------------------------------------------------
# 5. Allowlist filtering — non-tracked packages are skipped
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_allowlist_filtering_skips_non_tracked_packages(client, db):
    """Packages not in ANDROID_SEED_PACKAGES (i.e., not in allowlist) are skipped."""
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t5@test.com")

    payload = {
        "platform": "android",
        "events": [
            # This one IS in the seed list
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
            # This one is NOT tracked
            _android_ev(
                "app_focused", "com.obscure.untrackedapp", occurred_at="2026-05-23T10:06:00Z"
            ),
            _android_ev(
                "app_blurred", "com.obscure.untrackedapp", occurred_at="2026-05-23T10:07:00Z"
            ),
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202
    body = res.json()
    assert body["accepted"] == 2
    assert body["skipped"] == 2

    rows = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(rows) == 2
    assert all(r.app_package == "com.instagram.android" for r in rows)


# ---------------------------------------------------------------------------
# 6. Rollup correctness — paired app_focused/app_blurred → correct active_seconds
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollup_correctness_android_focus_blur_pair(client, db):
    """app_focused at T, app_blurred at T+300s → rollup has 300 active_seconds."""
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t6@test.com")

    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
        ],
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202

    from datetime import date

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(
                WellbeingDailyRollup.user_id == user_id,
                WellbeingDailyRollup.date == date(2026, 5, 23),
                WellbeingDailyRollup.platform == "android",
            )
        )
    ).scalar_one()
    assert rollup.app_package == "com.instagram.android"
    assert rollup.active_seconds == 300
    assert rollup.opens_count == 1
    assert rollup.scroll_burst_count == 0
    assert rollup.domain is None


# ---------------------------------------------------------------------------
# 7. Rollup idempotency — re-ingest same events, rollup unchanged
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollup_idempotency_android(client, db):
    """Rollup recompute is idempotent: same raw events → same rollup (single row, same value).

    We ingest a batch, then manually re-trigger rollup recompute. The rollup
    table should still have exactly one row with the correct active_seconds.
    """
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t7@test.com")

    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
        ],
    }
    headers = {"Authorization": f"Bearer {raw_token}"}

    res = await client.post("/api/wellbeing/events", headers=headers, json=payload)
    assert res.status_code == 202
    assert res.json() == {"accepted": 2, "skipped": 0}

    # Re-trigger rollup recompute (idempotency check)
    from datetime import date

    from app.domains.wellbeing.rollups import recompute_rollups_for_dates

    await recompute_rollups_for_dates(db, user_id, [date(2026, 5, 23)])

    rollups = (
        (
            await db.execute(
                select(WellbeingDailyRollup).where(
                    WellbeingDailyRollup.user_id == user_id,
                    WellbeingDailyRollup.platform == "android",
                )
            )
        )
        .scalars()
        .all()
    )
    # Exactly one rollup row, same value after recompute
    assert len(rollups) == 1
    assert rollups[0].active_seconds == 300
    assert rollups[0].opens_count == 1


# ---------------------------------------------------------------------------
# 8. Dedup — same (device_id, event_type, app_package, occurred_at) only stored once
#    within a single batch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dedup_android_events_within_batch(client, db):
    """Duplicate events within the same batch are deduplicated — only stored once."""
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t8@test.com")

    # Send a batch with duplicate events (same event_type, app_package, occurred_at)
    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.twitter.android", occurred_at="2026-05-23T11:00:00Z"),
            _android_ev("app_blurred", "com.twitter.android", occurred_at="2026-05-23T11:03:00Z"),
            # Duplicates of the above within the same batch
            _android_ev("app_focused", "com.twitter.android", occurred_at="2026-05-23T11:00:00Z"),
            _android_ev("app_blurred", "com.twitter.android", occurred_at="2026-05-23T11:03:00Z"),
        ],
    }
    headers = {"Authorization": f"Bearer {raw_token}"}

    res = await client.post("/api/wellbeing/events", headers=headers, json=payload)
    assert res.status_code == 202
    body = res.json()
    # 2 accepted, 2 skipped (the duplicates)
    assert body["accepted"] == 2
    assert body["skipped"] == 2

    rows = (
        (
            await db.execute(
                select(WellbeingEvent).where(
                    WellbeingEvent.user_id == user_id,
                    WellbeingEvent.platform == "android",
                )
            )
        )
        .scalars()
        .all()
    )
    # Only 2 events stored, not 4
    assert len(rows) == 2


# ---------------------------------------------------------------------------
# 9. summary() returns Android app data in by_domain with platform='android'
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_summary_returns_android_data(client, db):
    """GET /api/wellbeing/summary includes Android entries with platform='android'."""
    jwt_token, raw_token, user_id, _device_id = await _connected_device(client, "t9@test.com")

    # Ingest some Android data
    payload = {
        "platform": "android",
        "events": [
            _android_ev("app_focused", "com.instagram.android", occurred_at="2026-05-23T10:00:00Z"),
            _android_ev("app_blurred", "com.instagram.android", occurred_at="2026-05-23T10:05:00Z"),
        ],
    }
    await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )

    # Query summary
    res = await client.get(
        "/api/wellbeing/summary?start_date=2026-05-23&end_date=2026-05-23",
        headers={"Authorization": f"Bearer {jwt_token}"},
    )
    assert res.status_code == 200
    body = res.json()

    # Find the android entry in by_domain
    android_entries = [d for d in body["by_domain"] if d.get("platform") == "android"]
    assert len(android_entries) >= 1
    ig_entry = next(
        (d for d in android_entries if d["app_package"] == "com.instagram.android"), None
    )
    assert ig_entry is not None
    assert ig_entry["domain"] is None
    assert ig_entry["active_seconds"] == 300
    assert ig_entry["opens"] == 1
    assert ig_entry["category"] == "social"


# ---------------------------------------------------------------------------
# 10. Classifier returns correct category for known Android packages
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_classifier_android_packages():
    """classify() returns correct categories for known and unknown packages."""
    assert classify(app_package="com.instagram.android") == "social"
    assert classify(app_package="com.twitter.android") == "social"
    assert classify(app_package="com.google.android.youtube") == "entertainment"
    assert classify(app_package="com.netflix.mediaclient") == "entertainment"
    assert classify(app_package="com.google.android.apps.magazines") == "news"
    assert classify(app_package="com.linkedin.android") == "professional"
    assert classify(app_package="com.slack") == "professional"
    assert classify(app_package="com.unknown.app") == "other"


# ---------------------------------------------------------------------------
# 11. First device pairing seeds wellbeing_tracked_domains with ANDROID_SEED_PACKAGES
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_first_pairing_seeds_android_packages(client, db):
    """exchange_code seeds wellbeing_tracked_domains with ANDROID_SEED_PACKAGES (kind='android')."""
    _jwt, _raw_token, user_id, _device_id = await _connected_device(client, "t11@test.com")

    # Check that android tracked domains were seeded
    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(
                    WellbeingTrackedDomain.user_id == user_id,
                    WellbeingTrackedDomain.kind == "android",
                )
            )
        )
        .scalars()
        .all()
    )
    seeded_packages = {r.app_package for r in rows}
    expected_packages = set(ANDROID_SEED_PACKAGES)
    assert seeded_packages == expected_packages
    # All should be enabled
    assert all(r.enabled for r in rows)
    # capture_titles should be False for android
    assert all(not r.capture_titles for r in rows)
    # Each should have a category assigned
    assert all(r.category != "" for r in rows)


# ---------------------------------------------------------------------------
# 12. DELETE /domains/{identifier} supports Android package identifiers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_android_tracked_package_by_app_package(client, db):
    """Deleting an Android tracked item by package name should remove the android row."""
    jwt_token, _raw_token, user_id, _device_id = await _connected_device(client, "t12@test.com")
    headers = {"Authorization": f"Bearer {jwt_token}"}

    res = await client.post(
        "/api/wellbeing/domains",
        headers=headers,
        json={"app_package": "com.example.android", "category": "other"},
    )
    assert res.status_code == 200
    assert res.json()["app_package"] == "com.example.android"
    assert res.json()["kind"] == "android"

    res = await client.delete("/api/wellbeing/domains/com.example.android", headers=headers)
    assert res.status_code == 204

    rows = (
        (
            await db.execute(
                select(WellbeingTrackedDomain).where(
                    WellbeingTrackedDomain.user_id == user_id,
                    WellbeingTrackedDomain.kind == "android",
                    WellbeingTrackedDomain.app_package == "com.example.android",
                )
            )
        )
        .scalars()
        .all()
    )
    assert rows == []


# ---------------------------------------------------------------------------
# 13. Backward compatibility — existing browser payloads (no platform field) still work
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_backward_compat_web_payload_without_platform(client, db):
    """Legacy web payloads without platform field still work as before."""
    _jwt, raw_token, user_id, _device_id = await _connected_device(client, "t12@test.com")

    # Classic web payload — no "platform" field
    payload = {
        "events": [
            {
                "event_type": "tab_focused",
                "domain": "x.com",
                "title": "Home / X",
                "occurred_at": "2026-05-23T10:00:00Z",
            },
            {
                "event_type": "scroll_burst",
                "domain": "x.com",
                "occurred_at": "2026-05-23T10:00:30Z",
                "data": {"distance_px": 4200},
            },
            {
                "event_type": "tab_blurred",
                "domain": "x.com",
                "occurred_at": "2026-05-23T10:02:00Z",
            },
        ]
    }
    res = await client.post(
        "/api/wellbeing/events",
        headers={"Authorization": f"Bearer {raw_token}"},
        json=payload,
    )
    assert res.status_code == 202
    body = res.json()
    assert body["accepted"] == 3
    assert body["skipped"] == 0

    rows = (
        (await db.execute(select(WellbeingEvent).where(WellbeingEvent.user_id == user_id)))
        .scalars()
        .all()
    )
    assert len(rows) == 3
    # Platform defaults to "web" for non-android payloads
    assert all(r.platform == "web" for r in rows)
    assert all(r.domain == "x.com" for r in rows)
    assert all(r.app_package is None for r in rows)
