"""Tests for app.core.time helpers — today(), day_bounds(), and to_local()."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.core import time as core_time

IST = ZoneInfo("Asia/Kolkata")


def test_clock_entries_are_public():
    """ADR-0008: one seam for the user's day, including the storage shapes."""
    assert set(core_time.__all__) == {
        "today",
        "now",
        "day_bounds",
        "week_bounds",
        "user_tz",
        "to_local",
        # Added by #201 so the gcal rollup stops carrying its own copies.
        "to_naive_utc",
        "local_day_window_utc",
    }


def test_to_local_converts_naive_utc_to_ist_wall_clock():
    # Stored timestamps are UTC; the dialect hands them back naive.
    stored = datetime(2026, 1, 15, 12, 30)
    assert core_time.to_local(stored, IST) == datetime(2026, 1, 15, 18, 0, tzinfo=IST)
    assert core_time.to_local(stored, IST).hour == 18
    assert core_time.to_local(stored, IST).date() == date(2026, 1, 15)


def test_to_local_converts_aware_utc_and_handles_local_day_rollover():
    stored = datetime(2026, 1, 15, 19, 0, tzinfo=UTC)  # 00:30 IST on Jan 16
    local = core_time.to_local(stored, IST)
    assert local.hour == 0
    assert local.minute == 30
    assert local.date() == date(2026, 1, 16)


def test_to_local_is_identity_for_utc_user():
    stored = datetime(2026, 1, 15, 19, 0, tzinfo=UTC)
    assert core_time.to_local(stored, ZoneInfo("UTC")) == stored
    assert core_time.to_local(stored.replace(tzinfo=None), ZoneInfo("UTC")) == stored


def test_to_local_respects_dst_offset():
    london = ZoneInfo("Europe/London")
    winter = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)  # GMT, +0
    summer = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)  # BST, +1
    assert core_time.to_local(winter, london).hour == 12
    assert core_time.to_local(summer, london).hour == 13


class _FrozenDatetime(datetime):
    """A datetime subclass that returns a fixed instant from .now(tz)."""

    _frozen: datetime

    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        if tz is None:
            return cls._frozen.replace(tzinfo=None)
        return cls._frozen.astimezone(tz)


def _freeze(instant: datetime):
    """Patch datetime inside app.core.time so .now(UTC) returns ``instant``."""
    frozen_cls = type(
        "Frozen",
        (_FrozenDatetime,),
        {"_frozen": instant},
    )
    return patch("app.core.time.datetime", frozen_cls)


@pytest.mark.asyncio
async def test_today_returns_user_local_date_for_kolkata(db, sample_user):
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()

    # 2026-01-15 19:00 UTC = 2026-01-16 00:30 IST (next local day).
    instant = datetime(2026, 1, 15, 19, 0, 0, tzinfo=UTC)
    with _freeze(instant):
        result = await core_time.today(db, sample_user.id)

    assert result == date(2026, 1, 16)


@pytest.mark.asyncio
async def test_today_returns_utc_date_for_utc_user(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()

    instant = datetime(2026, 1, 15, 19, 0, 0, tzinfo=UTC)
    with _freeze(instant):
        result = await core_time.today(db, sample_user.id)

    assert result == date(2026, 1, 15)


@pytest.mark.asyncio
async def test_day_bounds_kolkata_maps_local_day_to_utc_window(db, sample_user):
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()

    start, end = await core_time.day_bounds(db, sample_user.id, date(2026, 1, 15))

    # IST midnight (2026-01-15 00:00) = 2026-01-14 18:30 UTC.
    assert start == datetime(2026, 1, 14, 18, 30, tzinfo=UTC)
    assert end == datetime(2026, 1, 15, 18, 30, tzinfo=UTC)


@pytest.mark.asyncio
async def test_day_bounds_utc_user_returns_midnight_utc_window(db, sample_user):
    sample_user.timezone = "UTC"
    await db.flush()

    start, end = await core_time.day_bounds(db, sample_user.id, date(2026, 1, 15))

    assert start == datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 1, 16, 0, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_day_bounds_returns_tz_aware_datetimes(db, sample_user):
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()

    start, end = await core_time.day_bounds(db, sample_user.id, date(2026, 1, 15))

    assert start.tzinfo == UTC
    assert end.tzinfo == UTC


@pytest.mark.asyncio
async def test_reads_timezone_per_call_no_cache(db, sample_user):
    """D-06: helper reads users.timezone on every call — proven by mid-stream tz update."""
    # 2026-01-15 19:00 UTC: IST date is 2026-01-16; UTC date is 2026-01-15.
    instant = datetime(2026, 1, 15, 19, 0, 0, tzinfo=UTC)

    sample_user.timezone = "UTC"
    await db.flush()
    with _freeze(instant):
        first = await core_time.today(db, sample_user.id)
    assert first == date(2026, 1, 15)

    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    with _freeze(instant):
        second = await core_time.today(db, sample_user.id)
    assert second == date(2026, 1, 16)
