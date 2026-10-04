"""Characterization + drift tests for the one session-pairing primitive.

The pairing rule — which events open and close a session, the
``UNTERMINATED_GRACE_SECONDS`` fallback, and the ``MAX_SESSION_SECONDS`` clamp —
lives once in ``rollups.iter_paired_sessions``. Every projection (rollup,
by-hour, Planner segment) derives from it, so these tests pin the edge cases
that used to be re-implemented inline and could drift.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.time import day_bounds
from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingDevice,
    WellbeingEvent,
)
from app.domains.wellbeing.rollups import (
    MAX_SESSION_SECONDS,
    UNTERMINATED_GRACE_SECONDS,
    _compute_active_seconds,
    _compute_android_active_seconds,
    iter_paired_sessions,
    recompute_rollups_for_dates,
)
from app.domains.wellbeing.service import _by_hour_from_events, planner_day_wellbeing

BASE = datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC)
DAY_END = datetime(2026, 5, 21, 0, 0, 0, tzinfo=UTC)
ANDROID_PKG = "com.instagram.android"


def _event(event_type, occurred_at, *, domain="x.com", app_package=None):
    return WellbeingEvent(
        user_id="u",
        device_id="d",
        event_type=event_type,
        domain=domain,
        app_package=app_package,
        occurred_at=occurred_at,
    )


def _web_focus_blur(seconds):
    return [
        _event("tab_focused", BASE),
        _event("tab_blurred", BASE + timedelta(seconds=seconds)),
    ]


def _android_focus_blur(seconds):
    return [
        _event("app_focused", BASE, domain=None, app_package=ANDROID_PKG),
        _event(
            "app_blurred",
            BASE + timedelta(seconds=seconds),
            domain=None,
            app_package=ANDROID_PKG,
        ),
    ]


# --- Primitive: one rule, two platforms -------------------------------------


def test_iter_paired_sessions_infers_platform_and_clamps():
    (window,) = list(iter_paired_sessions(_web_focus_blur(7200), DAY_END))
    assert window.start == BASE
    assert window.end == BASE + timedelta(seconds=MAX_SESSION_SECONDS)
    assert window.seconds == MAX_SESSION_SECONDS


def test_iter_paired_sessions_explicit_platform_matches_inferred():
    events = _android_focus_blur(300)
    assert list(iter_paired_sessions(events, DAY_END)) == list(
        iter_paired_sessions(events, DAY_END, platform="android")
    )


# --- Web active-seconds characterization ------------------------------------


def test_web_terminated_session_counts_span():
    assert _compute_active_seconds(_web_focus_blur(120), DAY_END) == 120


def test_web_unterminated_session_closes_at_last_scroll_plus_grace():
    events = [
        _event("tab_focused", BASE),
        _event("scroll_burst", BASE + timedelta(seconds=15)),
        _event("scroll_burst", BASE + timedelta(seconds=40)),
    ]
    assert _compute_active_seconds(events, DAY_END) == 40 + UNTERMINATED_GRACE_SECONDS


def test_web_unterminated_session_without_scroll_uses_focus_plus_grace():
    assert _compute_active_seconds([_event("tab_focused", BASE)], DAY_END) == (
        UNTERMINATED_GRACE_SECONDS
    )


def test_web_session_longer_than_max_is_clamped():
    assert _compute_active_seconds(_web_focus_blur(7200), DAY_END) == MAX_SESSION_SECONDS


# --- Android active-seconds characterization --------------------------------


def test_android_terminated_session_counts_span():
    assert _compute_android_active_seconds(_android_focus_blur(300), DAY_END) == 300


def test_android_unterminated_session_uses_grace():
    events = [_event("app_focused", BASE, domain=None, app_package=ANDROID_PKG)]
    assert _compute_android_active_seconds(events, DAY_END) == UNTERMINATED_GRACE_SECONDS


def test_android_session_longer_than_max_is_clamped():
    assert (
        _compute_android_active_seconds(_android_focus_blur(7200), DAY_END) == MAX_SESSION_SECONDS
    )


# --- Rollup-level characterization (Android edge cases) ---------------------


async def _seed_device(db, sample_user) -> WellbeingDevice:
    device = WellbeingDevice(user_id=sample_user.id, name="T", token_hash="FAKE")
    db.add(device)
    await db.flush()
    return device


def _db_event(user_id, device_id, event_type, occurred_at, *, domain="x.com", app_package=None):
    return WellbeingEvent(
        user_id=user_id,
        device_id=device_id,
        event_type=event_type,
        domain=domain,
        app_package=app_package,
        occurred_at=occurred_at,
    )


@pytest.mark.asyncio
async def test_rollup_android_unterminated_uses_grace(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    db.add(
        _db_event(
            sample_user.id,
            device.id,
            "app_focused",
            BASE,
            domain=None,
            app_package=ANDROID_PKG,
        )
    )
    await db.flush()

    await recompute_rollups_for_dates(db, sample_user.id, {date(2026, 5, 20)})

    rollup = (
        await db.execute(
            select(WellbeingDailyRollup).where(WellbeingDailyRollup.user_id == sample_user.id)
        )
    ).scalar_one()
    assert rollup.active_seconds == UNTERMINATED_GRACE_SECONDS


@pytest.mark.asyncio
async def test_rollup_android_session_longer_than_max_is_clamped(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    db.add(
        _db_event(
            sample_user.id,
            device.id,
            "app_focused",
            BASE,
            domain=None,
            app_package=ANDROID_PKG,
        )
    )
    db.add(
        _db_event(
            sample_user.id,
            device.id,
            "app_blurred",
            BASE + timedelta(hours=2),
            domain=None,
            app_package=ANDROID_PKG,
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


# --- by_hour projects the same windows --------------------------------------


@pytest.mark.asyncio
async def test_by_hour_buckets_windows_by_start_hour(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    d = date(2026, 5, 20)
    nine = datetime(2026, 5, 20, 9, 0, tzinfo=UTC)
    three = datetime(2026, 5, 20, 15, 0, tzinfo=UTC)
    four = datetime(2026, 5, 20, 16, 0, tzinfo=UTC)
    db.add(_db_event(sample_user.id, device.id, "tab_focused", nine))
    db.add(_db_event(sample_user.id, device.id, "tab_blurred", nine + timedelta(seconds=60)))
    db.add(_db_event(sample_user.id, device.id, "tab_focused", three))
    db.add(_db_event(sample_user.id, device.id, "tab_blurred", three + timedelta(seconds=30)))
    # A forgotten-tab session at 16:00 — the window is clamped to 1800s.
    db.add(_db_event(sample_user.id, device.id, "tab_focused", four))
    db.add(_db_event(sample_user.id, device.id, "tab_blurred", four + timedelta(hours=2)))
    await db.flush()

    start_dt, end_dt = await day_bounds(db, sample_user.id, d)
    by_hour = {
        row["hour"]: row["active_seconds"]
        for row in await _by_hour_from_events(db, sample_user.id, start_dt, end_dt)
    }
    assert by_hour[9] == 60
    assert by_hour[15] == 30
    assert by_hour[16] == MAX_SESSION_SECONDS


@pytest.mark.asyncio
async def test_by_hour_buckets_android_windows(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    d = date(2026, 5, 20)
    ten = datetime(2026, 5, 20, 10, 0, tzinfo=UTC)
    db.add(
        _db_event(
            sample_user.id, device.id, "app_focused", ten, domain=None, app_package=ANDROID_PKG
        )
    )
    db.add(
        _db_event(
            sample_user.id,
            device.id,
            "app_blurred",
            ten + timedelta(minutes=5),
            domain=None,
            app_package=ANDROID_PKG,
        )
    )
    await db.flush()

    start_dt, end_dt = await day_bounds(db, sample_user.id, d)
    by_hour = {
        row["hour"]: row["active_seconds"]
        for row in await _by_hour_from_events(db, sample_user.id, start_dt, end_dt)
    }
    assert by_hour[10] == 300


# --- Planner segment clamp (the intended drift fix) -------------------------


@pytest.mark.asyncio
async def test_planner_segment_clamps_web_session_longer_than_max(db, sample_user):
    """``_segment_window`` now shares the rollup's clamp.

    Before the refactor the Planner drew a >1800s forgotten-tab session at its
    full terminator length while the rollup counted only 1800s.
    """
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, tzinfo=UTC)
    db.add(_db_event(sample_user.id, device.id, "tab_focused", base))
    db.add(_db_event(sample_user.id, device.id, "tab_blurred", base + timedelta(hours=2)))
    await db.flush()

    payload = await planner_day_wellbeing(db, sample_user.id, date(2026, 5, 20))

    segment = payload["segments"][0]
    assert segment["end"] - segment["start"] == timedelta(seconds=MAX_SESSION_SECONDS)
    assert segment["active_minutes"] == MAX_SESSION_SECONDS // 60


@pytest.mark.asyncio
async def test_planner_segment_clamps_android_session_longer_than_max(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    base = datetime(2026, 5, 20, 9, 0, tzinfo=UTC)
    db.add(
        _db_event(
            sample_user.id, device.id, "app_focused", base, domain=None, app_package=ANDROID_PKG
        )
    )
    db.add(
        _db_event(
            sample_user.id,
            device.id,
            "app_blurred",
            base + timedelta(hours=2),
            domain=None,
            app_package=ANDROID_PKG,
        )
    )
    await db.flush()

    payload = await planner_day_wellbeing(db, sample_user.id, date(2026, 5, 20))

    segment = payload["segments"][0]
    assert segment["end"] - segment["start"] == timedelta(seconds=MAX_SESSION_SECONDS)
