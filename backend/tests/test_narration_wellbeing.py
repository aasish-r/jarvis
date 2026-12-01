"""V3 wellbeing grounding: narration prompt + extraction prompt enrichment."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.narration import aggregate_day
from app.ai.prompts import daily_reflection_prompt
from app.domains.tasks.models import Task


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
            {"category": "social", "active_seconds": 50 * 60, "opens": 6},
            {"category": "entertainment", "active_seconds": 20 * 60, "opens": 4},
            {"category": "professional", "active_seconds": 10 * 60, "opens": 2},
        ],
        "by_hour": [{"hour": h, "active_seconds": 0} for h in range(24)],
        "top_distractions": [],
        "focus_block_compliance": [{"distraction_seconds": 125}],
    }


@pytest.mark.asyncio
async def test_aggregate_day_labels_digital_entertainment_and_focus_overlap(db, sample_user):
    fake = _fake_summary(active_minutes=80)
    with (
        patch(
            "app.domains.wellbeing.service.summary",
            new=AsyncMock(return_value=fake),
        ),
        patch(
            "app.domains.planner.service.list_slots_for_day",
            new=AsyncMock(
                return_value=[
                    SimpleNamespace(
                        block_type="focus",
                        starts_at=datetime(2026, 1, 1, tzinfo=UTC),
                        ends_at=datetime(2026, 1, 1, 1, tzinfo=UTC),
                    )
                ]
            ),
        ),
    ):
        data = await aggregate_day(db, sample_user.id, date.today())

    assert "wellbeing" in data
    assert data["wellbeing"]["digital_entertainment_minutes"] == 70
    assert data["wellbeing"]["digital_distraction_minutes"] == 2
    assert "attention_minutes" not in data["wellbeing"]
    distractions = data["wellbeing"]["top_distractions"]
    assert distractions[0] == {"domain": "reddit.com", "minutes": 50}
    assert distractions[1] == {"domain": "x.com", "minutes": 30}


@pytest.mark.asyncio
async def test_aggregate_day_skips_wellbeing_when_zero(db, sample_user):
    fake = _fake_summary(active_minutes=0)
    fake["totals"]["active_seconds"] = 0
    fake["by_domain"] = []
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(return_value=fake),
    ):
        data = await aggregate_day(db, sample_user.id, date.today())

    assert "wellbeing" not in data


@pytest.mark.asyncio
async def test_aggregate_day_swallows_wellbeing_errors(db, sample_user):
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(side_effect=RuntimeError("boom")),
    ):
        # Must not raise; narration must keep working for V1-only users.
        data = await aggregate_day(db, sample_user.id, date.today())
    assert "wellbeing" not in data


@pytest.mark.asyncio
async def test_aggregate_day_uses_task_completion_time_not_open_task_edits(db, sample_user):
    day = date(2026, 8, 2)
    sample_user.timezone = "UTC"
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="Finished task",
                status="done",
                completed_at=datetime(2026, 8, 2, 12, tzinfo=UTC),
            ),
            Task(
                user_id=sample_user.id,
                title="Edited open task",
                status="confirmed",
                updated_at=datetime(2026, 8, 2, 12, tzinfo=UTC),
            ),
        ]
    )
    await db.flush()

    data = await aggregate_day(db, sample_user.id, day)

    assert data["tasks_completed"] == [{"title": "Finished task", "goal_id": None}]


@pytest.mark.asyncio
async def test_aggregate_day_has_no_mental_key_and_still_builds(db, sample_user):
    """#550 removed mood logging: the reflection aggregate never carries `mental`."""
    day = date(2026, 8, 3)
    sample_user.timezone = "UTC"
    db.add(
        Task(
            user_id=sample_user.id,
            title="Wrote the report",
            status="done",
            completed_at=datetime(2026, 8, 3, 12, tzinfo=UTC),
        )
    )
    await db.flush()

    data = await aggregate_day(db, sample_user.id, day)

    assert "mental" not in data
    assert data["tasks_completed"] == [{"title": "Wrote the report", "goal_id": None}]
    system, user = daily_reflection_prompt("Sam", 3, data)
    assert system and user


def test_daily_reflection_prompt_prohibits_calling_attention_physical_activity():
    today_data = {
        "wellbeing": {
            "digital_entertainment_minutes": 80,
            "digital_distraction_minutes": 20,
            "top_distractions": [
                {"domain": "reddit.com", "minutes": 50},
                {"domain": "x.com", "minutes": 30},
            ],
        }
    }
    system, user = daily_reflection_prompt("Test", 3, today_data)
    assert "digital_entertainment_minutes" in system.lower()
    assert "digital_distraction_minutes" in system.lower()
    assert "80" in user
    assert "reddit.com" in user
