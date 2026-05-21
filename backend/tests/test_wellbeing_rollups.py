"""Tests for wellbeing daily rollup recompute."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingDevice,
    WellbeingEvent,
    WellbeingTrackedDomain,
)
from app.domains.wellbeing.rollups import (
    MAX_SESSION_SECONDS,
    recompute_rollups_for_dates,
)


async def _seed_user_and_device(db, sample_user) -> WellbeingDevice:
    device = WellbeingDevice(
        user_id=sample_user.id,
        name="Test",
        token_hash="FAKE_HASH_FOR_TESTS",
    )
    db.add(device)
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id,
            domain="x.com",
            category="social",
            enabled=True,
            capture_titles=True,
        )
    )
    await db.flush()
    return device


def _ev(user_id, device_id, event_type, domain, occurred_at):
    return WellbeingEvent(
        user_id=user_id,
        device_id=device_id,
        event_type=event_type,
        domain=domain,
        occurred_at=occurred_at,
    )


@pytest.mark.asyncio
async def test_rollup_pairs_focused_and_blurred(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    db.add(_ev(sample_user.id, device.id, "tab_blurred", "x.com", base + timedelta(seconds=120)))
    await db.flush()

    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.domain == "x.com"
    assert rollup.opens_count == 1
    assert rollup.active_seconds == 120
    assert rollup.scroll_burst_count == 0
    assert rollup.category == "social"


@pytest.mark.asyncio
async def test_rollup_clamps_session_to_max(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    # 2 hours later — should be clamped to MAX_SESSION_SECONDS (1800).
    db.add(
        _ev(
            sample_user.id,
            device.id,
            "tab_blurred",
            "x.com",
            base + timedelta(hours=2),
        )
    )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.active_seconds == MAX_SESSION_SECONDS


@pytest.mark.asyncio
async def test_rollup_idle_terminates_session(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 10, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    db.add(_ev(sample_user.id, device.id, "idle_30s", "x.com", base + timedelta(seconds=60)))
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.active_seconds == 60


@pytest.mark.asyncio
async def test_rollup_unterminated_session_uses_grace(db, sample_user):
    """No terminator and no scroll activity → close at focus + grace (30s)."""
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.active_seconds == 30


@pytest.mark.asyncio
async def test_rollup_unterminated_session_uses_last_scroll_plus_grace(db, sample_user):
    """No terminator but scroll bursts present → close at last_scroll + grace.

    Regression test for the MV3 service-worker terminator-loss bug, where a
    short browsing session was being inflated to MAX_SESSION_SECONDS (30m).
    """
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    # User scrolls for ~40 seconds, then SW dies before blur fires.
    db.add(_ev(sample_user.id, device.id, "scroll_burst", "x.com", base + timedelta(seconds=15)))
    db.add(_ev(sample_user.id, device.id, "scroll_burst", "x.com", base + timedelta(seconds=40)))
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    # focus_at=0, last_scroll=40, grace=30 → session ends at 70s.
    assert rollup.active_seconds == 70


@pytest.mark.asyncio
async def test_rollup_unterminated_session_caps_at_eod(db, sample_user):
    """Grace must not push the session past the day boundary."""
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 23, 59, 50, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    # 10 seconds remain in the day; grace would suggest 30, but eod caps it.
    assert rollup.active_seconds == 10


@pytest.mark.asyncio
async def test_rollup_counts_scroll_bursts(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    for i in range(3):
        db.add(
            _ev(
                sample_user.id,
                device.id,
                "scroll_burst",
                "x.com",
                base + timedelta(seconds=i * 10),
            )
        )
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.scroll_burst_count == 3
    assert rollup.opens_count == 0
    assert rollup.active_seconds == 0


@pytest.mark.asyncio
async def test_rollup_respects_user_category_override(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    # Override category for x.com
    row = (
        await db.execute(
            select(WellbeingTrackedDomain).where(
                WellbeingTrackedDomain.user_id == sample_user.id,
                WellbeingTrackedDomain.domain == "x.com",
            )
        )
    ).scalar_one()
    row.category = "professional"
    await db.flush()

    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    await db.flush()
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.category == "professional"


@pytest.mark.asyncio
async def test_rollup_is_idempotent(db, sample_user):
    device = await _seed_user_and_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device.id, "tab_focused", "x.com", base))
    db.add(_ev(sample_user.id, device.id, "tab_blurred", "x.com", base + timedelta(seconds=30)))
    await db.flush()

    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rows = (
        (
            await db.execute(
                select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].active_seconds == 30


@pytest.mark.asyncio
async def test_rollup_per_device_no_double_counting(db, sample_user):
    """Two devices both showing x.com sessions should be summed, not de-duplicated."""
    device_a = await _seed_user_and_device(db, sample_user)
    device_b = WellbeingDevice(user_id=sample_user.id, name="B", token_hash="FAKE_HASH_B_FOR_TESTS")
    db.add(device_b)
    await db.flush()

    base = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
    db.add(_ev(sample_user.id, device_a.id, "tab_focused", "x.com", base))
    db.add(_ev(sample_user.id, device_a.id, "tab_blurred", "x.com", base + timedelta(seconds=60)))
    db.add(_ev(sample_user.id, device_b.id, "tab_focused", "x.com", base))
    db.add(_ev(sample_user.id, device_b.id, "tab_blurred", "x.com", base + timedelta(seconds=90)))
    await db.flush()

    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})
    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    # Two devices, sessions of 60 and 90 seconds. Per-device pairing.
    assert rollup.active_seconds == 150
    assert rollup.opens_count == 2
