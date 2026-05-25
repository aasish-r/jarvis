"""Tests for the week_bounds helper (Phase 9 — D-29).

Verifies Monday-anchored ISO-8601 week window in user's timezone.
"""

from datetime import UTC, date, datetime

import pytest

from app.core.time import week_bounds


@pytest.fixture
async def user_utc(db):
    """Create a user with UTC timezone."""
    from app.core.models import User

    user = User(email="utc@example.com", password_hash="x", name="UTC User", timezone="UTC")
    db.add(user)
    await db.flush()
    return user


@pytest.fixture
async def user_ist(db):
    """Create a user with Asia/Kolkata timezone (UTC+5:30)."""
    from app.core.models import User

    user = User(
        email="ist@example.com", password_hash="x", name="IST User", timezone="Asia/Kolkata"
    )
    db.add(user)
    await db.flush()
    return user


async def test_monday_returns_same_monday_to_next_monday(db, user_utc):
    """Monday 2026-05-25 should return Mon 25 00:00 UTC to Mon Jun 01 00:00 UTC."""
    d = date(2026, 5, 25)  # Monday
    start, end = await week_bounds(db, user_utc.id, d)
    assert start == datetime(2026, 5, 25, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 6, 1, 0, 0, 0, tzinfo=UTC)


async def test_wednesday_returns_that_weeks_monday(db, user_utc):
    """Wednesday 2026-05-20 should still return Monday 2026-05-18."""
    d = date(2026, 5, 20)  # Wednesday
    start, end = await week_bounds(db, user_utc.id, d)
    assert start == datetime(2026, 5, 18, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 5, 25, 0, 0, 0, tzinfo=UTC)


async def test_sunday_returns_that_weeks_monday(db, user_utc):
    """Sunday 2026-05-24 should return Monday 2026-05-18."""
    d = date(2026, 5, 24)  # Sunday
    start, end = await week_bounds(db, user_utc.id, d)
    assert start == datetime(2026, 5, 18, 0, 0, 0, tzinfo=UTC)
    assert end == datetime(2026, 5, 25, 0, 0, 0, tzinfo=UTC)


async def test_ist_timezone_produces_correct_utc_offset(db, user_ist):
    """Asia/Kolkata (UTC+5:30): Monday 00:00 IST = Sunday 18:30 UTC.

    For Wednesday 2026-05-20 in IST, the week's Monday is 2026-05-18.
    Monday 00:00 IST = 2026-05-17 18:30 UTC.
    Next Monday 00:00 IST = 2026-05-24 18:30 UTC.
    """
    d = date(2026, 5, 20)  # Wednesday in IST
    start, end = await week_bounds(db, user_ist.id, d)
    # Monday 2026-05-18 00:00 IST = 2026-05-17 18:30 UTC
    assert start == datetime(2026, 5, 17, 18, 30, 0, tzinfo=UTC)
    # Next Monday 2026-05-25 00:00 IST = 2026-05-24 18:30 UTC
    assert end == datetime(2026, 5, 24, 18, 30, 0, tzinfo=UTC)
