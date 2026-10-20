"""Tests for wellbeing summary() service and GET /api/wellbeing/summary."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingEvent,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.rollups import recompute_rollups_for_dates
from app.domains.wellbeing.service import summary as compute_summary


async def _setup(db, user_id: str) -> WellbeingDevice:
    device = WellbeingDevice(user_id=user_id, name="T", token_hash="FAKE_HASH_FOR_TESTS")
    db.add(device)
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
        WellbeingTrackedDomain(
            user_id=user_id,
            domain="youtube.com",
            category="entertainment",
            enabled=True,
            capture_titles=True,
        )
    )
    await db.flush()
    return device


def _ev(user_id, device_id, event_type, domain, occurred_at, title=None):
    return WellbeingEvent(
        user_id=user_id,
        device_id=device_id,
        event_type=event_type,
        domain=domain,
        title=title,
        occurred_at=occurred_at,
    )


@pytest.mark.asyncio
async def test_summary_empty_returns_zero_totals(db, sample_user):
    out = await compute_summary(db, sample_user.id, date(2026, 5, 20), date(2026, 5, 20))
    assert out["range"] == {"start": date(2026, 5, 20), "end": date(2026, 5, 20)}
    assert out["totals"] == {"active_seconds": 0, "opens": 0, "scroll_bursts": 0}
    assert out["by_domain"] == []
    assert out["by_category"] == []
    assert out["by_hour"] == [{"hour": h, "active_seconds": 0} for h in range(24)]
    assert out["top_distractions"] == []
    assert out["focus_block_compliance"] == []


@pytest.mark.asyncio
async def test_summary_aggregates_across_domains_and_categories(db, sample_user):
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    # x.com — 2 minutes of focus + 1 scroll burst
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base, title="Home / X"))
    db.add(_ev(sample_user.id, device.id, "scroll_burst", "x.com", base + timedelta(seconds=30)))
    db.add(_ev(sample_user.id, device.id, "tab_blurred", "x.com", base + timedelta(seconds=120)))
    # youtube.com — 5 minutes of focus
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "youtube.com",
            base + timedelta(minutes=10),
            title="Videos",
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "youtube.com",
            base + timedelta(minutes=15),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(db, sample_user.id, d, d)
    assert out["totals"]["active_seconds"] == 120 + 300
    assert out["totals"]["opens"] == 2
    assert out["totals"]["scroll_bursts"] == 1
    domains = {r["domain"]: r for r in out["by_domain"]}
    assert domains["youtube.com"]["active_seconds"] == 300
    assert domains["x.com"]["active_seconds"] == 120
    # by_domain is sorted desc by active_seconds.
    assert out["by_domain"][0]["domain"] == "youtube.com"
    cats = {c["category"]: c for c in out["by_category"]}
    assert cats["entertainment"]["active_seconds"] == 300
    assert cats["social"]["active_seconds"] == 120


@pytest.mark.asyncio
async def test_summary_by_hour_uses_raw_events(db, sample_user):
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    # sample_user is Asia/Kolkata (UTC+05:30): 09:00 UTC = 14:30 IST, 15:00 UTC = 20:30 IST.
    # 9am UTC session — 60s
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 9, 1, 0, tzinfo=UTC),
        )
    )
    # 3pm session — 30s
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 15, 0, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 15, 0, 30, tzinfo=UTC),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(db, sample_user.id, d, d)
    by_hour = {h["hour"]: h["active_seconds"] for h in out["by_hour"]}
    assert by_hour[14] == 60
    assert by_hour[20] == 30
    assert by_hour[0] == 0
    assert sum(by_hour.values()) == 90


@pytest.mark.asyncio
async def test_summary_by_hour_buckets_evening_by_local_hour_for_ist(db, sample_user):
    """UTC+05:30 regression (#168): an 18:00 IST session is 12:30 UTC.

    The old ``by_hour`` was UTC-indexed, so this session landed in hour 12.
    """
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 12, 30, 0, tzinfo=UTC),  # 18:00 IST
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 12, 31, 0, tzinfo=UTC),  # 18:01 IST
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(db, sample_user.id, d, d)
    by_hour = {h["hour"]: h["active_seconds"] for h in out["by_hour"]}
    assert by_hour[18] == 60
    assert by_hour[12] == 0


@pytest.mark.asyncio
async def test_summary_top_distractions_includes_titles(db, sample_user):
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base, title="Title A"))
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            base + timedelta(seconds=60),
            title="Title A",
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            base + timedelta(seconds=120),
            title="Title B",
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            base + timedelta(seconds=180),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(db, sample_user.id, d, d)
    top = out["top_distractions"]
    assert len(top) == 1
    assert top[0]["domain"] == "x.com"
    assert "Title A" in top[0]["top_titles"]
    assert "Title B" in top[0]["top_titles"]


@pytest.mark.asyncio
async def test_summary_range_filtering(db, sample_user):
    device = await _setup(db, sample_user.id)
    # Day 1 — 60s
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 19, 9, 0, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 19, 9, 1, 0, tzinfo=UTC),
        )
    )
    # Day 2 — 90s
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 9, 1, 30, tzinfo=UTC),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 19), date(2026, 5, 20)})

    only_d1 = await compute_summary(db, sample_user.id, date(2026, 5, 19), date(2026, 5, 19))
    assert only_d1["totals"]["active_seconds"] == 60
    only_d2 = await compute_summary(db, sample_user.id, date(2026, 5, 20), date(2026, 5, 20))
    assert only_d2["totals"]["active_seconds"] == 90
    both = await compute_summary(db, sample_user.id, date(2026, 5, 19), date(2026, 5, 20))
    assert both["totals"]["active_seconds"] == 150


@pytest.mark.asyncio
async def test_summary_focus_blocks_compliance(db, sample_user):
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    # 9:00 -> 11:00 focus block. User opened x.com twice during it for ~120s total.
    block_start = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    block_end = datetime(2026, 5, 20, 11, 0, 0, tzinfo=UTC)
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 9, 30, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 9, 31, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 10, 30, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 10, 31, 0, tzinfo=UTC),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(
        db,
        sample_user.id,
        d,
        d,
        focus_blocks=[(block_start, block_end)],
    )
    assert len(out["focus_block_compliance"]) == 1
    fbc = out["focus_block_compliance"][0]
    assert fbc["distraction_seconds"] == 120
    assert fbc["opens_during_block"] == 2
    assert fbc["top_domain"] == "x.com"


@pytest.mark.asyncio
async def test_summary_ignores_focus_block_without_end(db, sample_user):
    device = await _setup(db, sample_user.id)
    d = date(2026, 5, 20)
    block_start = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_focused",
            "x.com",
            datetime(2026, 5, 20, 9, 30, 0, tzinfo=UTC),
        )
    )
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            datetime(2026, 5, 20, 9, 31, 0, tzinfo=UTC),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {d})

    out = await compute_summary(db, sample_user.id, d, d, focus_blocks=[(block_start, None)])
    assert out["focus_block_compliance"] == []


@pytest.mark.asyncio
async def test_summary_endpoint_requires_jwt(client):
    res = await client.get("/api/wellbeing/summary?start_date=2026-05-20&end_date=2026-05-20")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_summary_endpoint_returns_shape(client, db):
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "sum@e.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Sum",
        },
    )
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    res = await client.get(
        "/api/wellbeing/summary?start_date=2026-05-20&end_date=2026-05-20",
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["range"] == {"start": "2026-05-20", "end": "2026-05-20"}
    assert body["totals"] == {"active_seconds": 0, "opens": 0, "scroll_bursts": 0}
    assert len(body["by_hour"]) == 24


@pytest.mark.asyncio
async def test_summary_endpoint_rejects_inverted_range(client):
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "sum2@e.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Sum",
        },
    )
    token = reg.json()["token"]
    res = await client.get(
        "/api/wellbeing/summary?start_date=2026-05-21&end_date=2026-05-20",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 400
