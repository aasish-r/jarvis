"""V3-M2: extraction-engine wellbeing grounding."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.extraction import ExtractionEngine
from app.ai.prompts import extraction_prompt
from app.ai.schemas import FullExtractionResult, TriageResult


def _wellbeing_summary(active_minutes: int = 80) -> dict:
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
        ],
        "by_category": [
            {"category": "social", "active_seconds": 80 * 60, "opens": 12},
        ],
        "by_hour": [{"hour": h, "active_seconds": 0} for h in range(24)],
        "top_distractions": [],
        "focus_block_compliance": [],
    }


def test_extraction_prompt_includes_wellbeing_when_given():
    triaged = {
        "has_tasks": False,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
        "has_goal_progress": True,
        "has_task_action": False,
        "has_journal_reflection": True,
    }
    wellbeing = {
        "active_minutes": 80,
        "by_category": [{"category": "social", "active_seconds": 4800, "opens": 12}],
    }
    system, _user = extraction_prompt(
        "scrolled too much today",
        triaged,
        [],
        today=date.today(),
        wellbeing_context=wellbeing,
    )
    assert "wellbeing today" in system.lower()
    assert "active_minutes" in system
    assert "80" in system
    assert "social" in system


def test_extraction_prompt_omits_wellbeing_when_none():
    triaged = {
        "has_tasks": True,
        "has_fitness": False,
        "has_nutrition": False,
        "has_sleep": False,
        "has_mental": False,
        "has_events": False,
        "has_goal_progress": False,
        "has_task_action": False,
        "has_journal_reflection": False,
    }
    system, _user = extraction_prompt(
        "buy milk",
        triaged,
        [],
        today=date.today(),
        wellbeing_context=None,
    )
    assert "wellbeing today" not in system.lower()


@pytest.mark.asyncio
async def test_engine_loads_wellbeing_when_reflection_and_data(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    captured: dict = {}

    async def fake_generic_extract(text, triage, goals=None, today=None, **kwargs):
        captured["wellbeing_context"] = kwargs.get("wellbeing_context")
        captured["active_tasks"] = kwargs.get("active_tasks")
        return FullExtractionResult(items=[])

    engine = ExtractionEngine(llm=AsyncMock())
    with (
        patch.object(engine, "triage", new=AsyncMock(return_value=triage)),
        patch.object(engine.generic_extractor, "extract", side_effect=fake_generic_extract),
        patch(
            "app.domains.wellbeing.service.summary",
            new=AsyncMock(return_value=_wellbeing_summary(active_minutes=80)),
        ),
    ):
        await engine.run("scrolled too much today", db=db, user_id=sample_user.id)

    assert captured["wellbeing_context"] is not None
    assert captured["wellbeing_context"]["active_minutes"] == 80
    assert captured["wellbeing_context"]["by_category"][0]["category"] == "social"


@pytest.mark.asyncio
async def test_engine_skips_wellbeing_when_no_reflection_flag(db, sample_user):
    triage = TriageResult(has_tasks=True)
    captured: dict = {}

    async def fake_generic_extract(text, triage, goals=None, today=None, **kwargs):
        captured["wellbeing_context"] = kwargs.get("wellbeing_context")
        return FullExtractionResult(items=[])

    engine = ExtractionEngine(llm=AsyncMock())
    summary_mock = AsyncMock(return_value=_wellbeing_summary(active_minutes=80))
    with (
        patch.object(engine, "triage", new=AsyncMock(return_value=triage)),
        patch.object(engine.generic_extractor, "extract", side_effect=fake_generic_extract),
        patch("app.domains.wellbeing.service.summary", new=summary_mock),
    ):
        await engine.run("buy milk", db=db, user_id=sample_user.id)

    assert captured["wellbeing_context"] is None
    summary_mock.assert_not_called()


@pytest.mark.asyncio
async def test_engine_skips_wellbeing_when_zero_data(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    captured: dict = {}

    async def fake_generic_extract(text, triage, goals=None, today=None, **kwargs):
        captured["wellbeing_context"] = kwargs.get("wellbeing_context")
        return FullExtractionResult(items=[])

    empty = _wellbeing_summary(active_minutes=0)
    empty["totals"]["active_seconds"] = 0
    engine = ExtractionEngine(llm=AsyncMock())
    with (
        patch.object(engine, "triage", new=AsyncMock(return_value=triage)),
        patch.object(engine.generic_extractor, "extract", side_effect=fake_generic_extract),
        patch(
            "app.domains.wellbeing.service.summary",
            new=AsyncMock(return_value=empty),
        ),
    ):
        await engine.run("scrolled too much today", db=db, user_id=sample_user.id)

    assert captured["wellbeing_context"] is None


@pytest.mark.asyncio
async def test_engine_swallows_wellbeing_errors(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    captured: dict = {}

    async def fake_generic_extract(text, triage, goals=None, today=None, **kwargs):
        captured["wellbeing_context"] = kwargs.get("wellbeing_context")
        return FullExtractionResult(items=[])

    engine = ExtractionEngine(llm=AsyncMock())
    with (
        patch.object(engine, "triage", new=AsyncMock(return_value=triage)),
        patch.object(engine.generic_extractor, "extract", side_effect=fake_generic_extract),
        patch(
            "app.domains.wellbeing.service.summary",
            new=AsyncMock(side_effect=RuntimeError("boom")),
        ),
    ):
        # Must not raise; pipeline keeps running.
        result = await engine.run("scrolled today", db=db, user_id=sample_user.id)

    assert result.items == []
    assert captured["wellbeing_context"] is None
