"""Characterization + drift tests for the one session-pairing seam.

The pairing rule has two halves, each owned once: ``sessions.group_sessions``
is the open/close state machine, and ``rollups.iter_paired_sessions`` (wrapped
publicly as ``sessions.session_seconds``) owns the
``UNTERMINATED_GRACE_SECONDS`` fallback and the ``MAX_SESSION_SECONDS`` clamp.
Every projection (rollup, by-hour, Planner segment, mental's reality overlay)
derives from those, so these tests pin the edge cases that used to be
re-implemented inline and could drift.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.time import day_bounds
from app.domains.mental.reality_overlay import get_reality_overlay
from app.domains.planner.models import TimeBlock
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
from app.domains.wellbeing.sessions import (
    ensure_utc,
    group_sessions,
    session_seconds,
    source_label,
)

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


# --- Public seam: grouping edge cases ---------------------------------------


def test_source_label_is_raw_and_prefers_domain_over_package():
    assert source_label(_event("tab_focused", BASE, domain="X.COM")) == "x.com"
    assert (
        source_label(_event("app_focused", BASE, domain=None, app_package=ANDROID_PKG))
        == ANDROID_PKG
    )
    assert source_label(_event("tab_focused", BASE, domain=None, app_package=None)) is None


def test_group_sessions_empty_and_scroll_before_first_open_is_ignored():
    assert group_sessions([]) == []
    events = [
        _event("scroll_burst", BASE),
        _event("tab_blurred", BASE + timedelta(seconds=1)),
        _event("tab_focused", BASE + timedelta(seconds=10)),
        _event("tab_blurred", BASE + timedelta(seconds=20)),
    ]
    assert group_sessions(events) == [[events[2], events[3]]]


def test_group_sessions_splits_on_new_open_and_ignores_post_close_events():
    events = [
        _event("tab_focused", BASE),
        _event("tab_focused", BASE + timedelta(seconds=5)),
        _event("tab_blurred", BASE + timedelta(seconds=10)),
        _event("scroll_burst", BASE + timedelta(seconds=15)),  # no session open
    ]
    assert group_sessions(events) == [[events[0]], [events[1], events[2]]]


@pytest.mark.parametrize("terminator", ["tab_blurred", "idle_30s", "tab_closed"])
def test_group_sessions_closes_on_each_web_terminator(terminator):
    events = [_event("tab_focused", BASE), _event(terminator, BASE + timedelta(seconds=5))]
    assert group_sessions(events) == [events]


def test_group_sessions_closes_android_on_blur_and_keeps_unterminated_tail():
    events = [
        _event("app_focused", BASE, domain=None, app_package=ANDROID_PKG),
        _event(
            "app_blurred",
            BASE + timedelta(seconds=5),
            domain=None,
            app_package=ANDROID_PKG,
        ),
        _event("app_focused", BASE + timedelta(seconds=30), domain=None, app_package=ANDROID_PKG),
    ]
    assert group_sessions(events) == [[events[0], events[1]], [events[2]]]


def test_session_seconds_respects_the_callers_end_bound():
    web_open = [_event("tab_focused", BASE)]
    android_open = [_event("app_focused", BASE, domain=None, app_package=ANDROID_PKG)]
    bound = BASE + timedelta(seconds=10)
    assert session_seconds(web_open, bound) == 10
    assert session_seconds(android_open, bound) == 10


def test_session_seconds_infers_platform_from_the_open_event():
    """A mixed payload (web open carrying an app package) stays web.

    This is the rule the reality overlay used before the seam: it picked the
    platform from the opening event type, not from ``app_package``.
    """
    events = [
        _event("tab_focused", BASE, domain="instagram.com", app_package=ANDROID_PKG),
        _event(
            "tab_blurred",
            BASE + timedelta(seconds=60),
            domain="instagram.com",
            app_package=ANDROID_PKG,
        ),
    ]
    assert session_seconds(events, DAY_END) == 60


def test_session_seconds_clamps_and_applies_unterminated_grace():
    assert session_seconds(_web_focus_blur(7200), DAY_END) == MAX_SESSION_SECONDS
    unterminated = [
        _event("tab_focused", BASE),
        _event("scroll_burst", BASE + timedelta(seconds=40)),
    ]
    assert session_seconds(unterminated, DAY_END) == 40 + UNTERMINATED_GRACE_SECONDS


# --- Seam parity: Planner segments and the reality overlay share bounds -----


@pytest.mark.asyncio
async def test_wellbeing_and_reality_overlay_share_session_boundaries(db, sample_user):
    """Both projections derive identical session boundaries from the same events.

    Labels intentionally differ: wellbeing canonicalises Android packages while
    the reality overlay reports the raw package name.
    """
    sample_user.timezone = "UTC"
    await db.flush()
    device = await _seed_device(db, sample_user)
    day = date(2026, 5, 20)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=datetime(2026, 5, 20, 0, 0, 0),
        ends_at=datetime(2026, 5, 21, 0, 0, 0),
        status="planned",
    )
    db.add(block)

    three = datetime(2026, 5, 20, 3, 0, tzinfo=UTC)
    nine = datetime(2026, 5, 20, 9, 0, tzinfo=UTC)
    ten = datetime(2026, 5, 20, 10, 0, tzinfo=UTC)
    db.add_all(
        [
            # Forgotten tab: both projections clamp it to 1800s.
            _db_event(sample_user.id, device.id, "tab_focused", three),
            _db_event(sample_user.id, device.id, "tab_blurred", three + timedelta(hours=2)),
            # Terminated web session.
            _db_event(sample_user.id, device.id, "tab_focused", nine),
            _db_event(sample_user.id, device.id, "scroll_burst", nine + timedelta(seconds=15)),
            _db_event(sample_user.id, device.id, "tab_blurred", nine + timedelta(seconds=120)),
            # Two unterminated web sessions: each closes at focus + 30s grace.
            _db_event(sample_user.id, device.id, "tab_focused", nine + timedelta(minutes=10)),
            _db_event(sample_user.id, device.id, "tab_focused", nine + timedelta(minutes=20)),
            # Terminated Android session.
            _db_event(
                sample_user.id,
                device.id,
                "app_focused",
                ten,
                domain=None,
                app_package=ANDROID_PKG,
            ),
            _db_event(
                sample_user.id,
                device.id,
                "app_blurred",
                ten + timedelta(minutes=5),
                domain=None,
                app_package=ANDROID_PKG,
            ),
        ]
    )
    await db.flush()

    payload = await planner_day_wellbeing(db, sample_user.id, day)
    overlay = await get_reality_overlay(db, sample_user.id, day)
    reality = overlay[str(block.id)]

    segments = payload["segments"]
    opens = reality["opens"]
    assert len(segments) == len(opens) == 5

    segment_bounds = [(segment["start"], segment["end"]) for segment in segments]
    overlay_bounds = [
        (
            ensure_utc(datetime.fromisoformat(record["at"])),
            ensure_utc(datetime.fromisoformat(record["at"]))
            + timedelta(seconds=record["duration_seconds"]),
        )
        for record in opens
    ]
    assert segment_bounds == overlay_bounds

    # Product call preserved: wellbeing canonicalises, the overlay stays raw.
    android_segment = next(segment for segment in segments if segment["label"] == "Instagram")
    android_open = next(record for record in opens if record["label"] == ANDROID_PKG)
    assert android_segment["start"] == ensure_utc(datetime.fromisoformat(android_open["at"]))
