"""V3 wellbeing grounding: narration prompt + extraction prompt enrichment."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.narration import _aggregate_today
from app.ai.prompts import narration_prompt


def _fake_summary(active_minutes: int = 80) -> dict:
    return {
        "range": {"start": date.today(), "end": date.today()},
        "totals": {
            "active_seconds": active_minutes * 60,
            "opens": 12,
            "scroll_bursts": 4,
        },
        "by_domain": [
            {
                "domain": "reddit.com",
                "category": "social",
                "active_seconds": 50 * 60,
                "opens": 6,
                "scroll_bursts": 2,
            },
            {
                "domain": "x.com",
                "category": "social",
                "active_seconds": 30 * 60,
                "opens": 6,
                "scroll_bursts": 2,
            },
        ],
        "by_category": [
            {"category": "social", "active_seconds": 80 * 60, "opens": 12},
        ],
        "by_hour": [{"hour": h, "active_seconds": 0} for h in range(24)],
        "top_distractions": [],
        "focus_block_compliance": [],
    }


@pytest.mark.asyncio
async def test_aggregate_today_includes_wellbeing_when_data(db, sample_user):
    fake = _fake_summary(active_minutes=80)
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(return_value=fake),
    ):
        data = await _aggregate_today(db, sample_user.id)

    assert "wellbeing" in data
    assert data["wellbeing"]["active_minutes"] == 80
    distractions = data["wellbeing"]["top_distractions"]
    assert distractions[0] == {"domain": "reddit.com", "minutes": 50}
    assert distractions[1] == {"domain": "x.com", "minutes": 30}


@pytest.mark.asyncio
async def test_aggregate_today_skips_wellbeing_when_zero(db, sample_user):
    fake = _fake_summary(active_minutes=0)
    fake["totals"]["active_seconds"] = 0
    fake["by_domain"] = []
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(return_value=fake),
    ):
        data = await _aggregate_today(db, sample_user.id)

    assert "wellbeing" not in data


@pytest.mark.asyncio
async def test_aggregate_today_swallows_wellbeing_errors(db, sample_user):
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(side_effect=RuntimeError("boom")),
    ):
        # Must not raise; narration must keep working for V1-only users.
        data = await _aggregate_today(db, sample_user.id)
    assert "wellbeing" not in data


def test_narration_prompt_renders_wellbeing_block():
    today_data = {
        "wellbeing": {
            "active_minutes": 80,
            "top_distractions": [
                {"domain": "reddit.com", "minutes": 50},
                {"domain": "x.com", "minutes": 30},
            ],
        }
    }
    system, user = narration_prompt("Test", 3, today_data, None)
    # System prompt must invite the model to reference wellbeing.
    assert "wellbeing" in system.lower()
    # User block carries the actual numbers for grounding.
    assert "80" in user
    assert "reddit.com" in user
