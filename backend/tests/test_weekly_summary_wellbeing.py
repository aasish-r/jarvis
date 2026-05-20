"""V3-M3: weekly summary wellbeing_week field."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.domains.weekly_summaries.models import WeeklySummary
from app.domains.weekly_summaries.schemas import WeeklySummaryResponse
from app.domains.weekly_summaries.service import (
    _attach_wellbeing,
    _compute_wellbeing_week,
)
from app.domains.wellbeing.models import (
    WellbeingDailyRollup,
    WellbeingDevice,
    WellbeingEvent,
)


@pytest.mark.asyncio
async def test_compute_wellbeing_week_returns_none_when_empty(db, sample_user):
    out = await _compute_wellbeing_week(db, sample_user.id, date(2026, 5, 18), date(2026, 5, 24))
    assert out is None


@pytest.mark.asyncio
async def test_compute_wellbeing_week_returns_block_when_data(db, sample_user):
    device = WellbeingDevice(user_id=sample_user.id, name="Lap", token_hash="HASH")
    db.add(device)
    await db.flush()

    # Seed a rollup so summary() returns non-zero.
    db.add(
        WellbeingDailyRollup(
            user_id=sample_user.id,
            date=date(2026, 5, 20),
            domain="reddit.com",
            category="social",
            opens_count=4,
            active_seconds=3000,  # 50 min
            scroll_burst_count=2,
        )
    )
    db.add(
        WellbeingDailyRollup(
            user_id=sample_user.id,
            date=date(2026, 5, 21),
            domain="x.com",
            category="social",
            opens_count=2,
            active_seconds=1800,  # 30 min
            scroll_burst_count=1,
        )
    )
    # Need an event for by_hour computation; doesn't affect totals from rollups.
    db.add(
        WellbeingEvent(
            user_id=sample_user.id,
            device_id=device.id,
            event_type="tab_focused",
            domain="reddit.com",
            occurred_at=datetime(2026, 5, 20, 9, 0, 0, tzinfo=UTC),
        )
    )
    await db.flush()

    out = await _compute_wellbeing_week(db, sample_user.id, date(2026, 5, 18), date(2026, 5, 24))
    assert out is not None
    assert out["active_minutes"] == 80  # 3000+1800 sec / 60
    cats = {c["category"]: c for c in out["by_category"]}
    assert "social" in cats
    domains = [d["domain"] for d in out["top_distractions"]]
    assert "reddit.com" in domains
    assert "x.com" in domains


@pytest.mark.asyncio
async def test_attach_wellbeing_sets_attribute(db, sample_user):
    summary = WeeklySummary(
        user_id=sample_user.id,
        week_start=date(2026, 5, 18),
        narrative="x",
        patterns=[],
        wins=None,
        promises=[],
        reflection_question="q",
        push_level_used=3,
    )
    db.add(summary)
    await db.flush()

    await _attach_wellbeing(db, sample_user.id, summary)
    assert summary.wellbeing_week is None  # no data seeded

    response = WeeklySummaryResponse.model_validate(summary)
    assert response.wellbeing_week is None


@pytest.mark.asyncio
async def test_response_serializes_wellbeing_week_when_present(db, sample_user):
    summary = WeeklySummary(
        user_id=sample_user.id,
        week_start=date(2026, 5, 18),
        narrative="x",
        patterns=[],
        wins=None,
        promises=[],
        reflection_question="q",
        push_level_used=3,
    )
    db.add(summary)
    await db.flush()

    summary.wellbeing_week = {
        "active_minutes": 80,
        "by_category": [],
        "top_distractions": [{"domain": "reddit.com", "minutes": 50}],
    }
    response = WeeklySummaryResponse.model_validate(summary)
    assert response.wellbeing_week == {
        "active_minutes": 80,
        "by_category": [],
        "top_distractions": [{"domain": "reddit.com", "minutes": 50}],
    }
