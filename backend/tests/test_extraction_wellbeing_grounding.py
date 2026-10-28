"""Wellbeing grounding in the typed extraction pipeline (V3-M2).

The old ``ExtractionEngine`` assembled wellness/active-task/learning context
before its prompt; the pipeline does the same in ``_gather_context``. These
tests pin the behaviour through the public ``extract_items`` seam by inspecting
the system prompt the model receives, so they do not reach into a deleted class.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.prompts import extraction_prompt
from app.ai.schemas import FullExtractionResult, TriageResult

TODAY = date(2026, 10, 28)


def _wellbeing_summary(active_minutes: int = 80) -> dict:
    return {
        "range": {"start": TODAY, "end": TODAY},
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


class _CaptureLLM:
    """Triage first, then record the extraction system prompt."""

    def __init__(self, triage: TriageResult):
        self.triage = triage
        self.systems: list[str] = []

    async def complete(self, user, *, response_model, system_prompt=None, temperature=None):
        if response_model is TriageResult:
            return self.triage
        self.systems.append(system_prompt or "")
        return FullExtractionResult(items=[])


async def _extract(db, user_id: str, text: str, llm):
    from app.ai.extraction_pipeline import extract_items

    return await extract_items(db, user_id, text, today=TODAY, llm=llm, goals=[])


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
        today=TODAY,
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
        today=TODAY,
        wellbeing_context=None,
    )
    assert "wellbeing today" not in system.lower()


@pytest.mark.asyncio
async def test_pipeline_loads_wellbeing_when_reflection_and_data(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    llm = _CaptureLLM(triage)
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(return_value=_wellbeing_summary(active_minutes=80)),
    ):
        await _extract(db, sample_user.id, "scrolled too much today", llm)

    system = llm.systems[0]
    assert "active_minutes" in system
    assert "80" in system
    assert "social" in system


@pytest.mark.asyncio
async def test_pipeline_skips_wellbeing_when_no_reflection_flag(db, sample_user):
    triage = TriageResult(has_tasks=True)
    llm = _CaptureLLM(triage)
    summary_mock = AsyncMock(return_value=_wellbeing_summary(active_minutes=80))
    with patch("app.domains.wellbeing.service.summary", new=summary_mock):
        await _extract(db, sample_user.id, "buy milk", llm)

    summary_mock.assert_not_called()
    assert "active_minutes" not in llm.systems[0]


@pytest.mark.asyncio
async def test_pipeline_skips_wellbeing_when_zero_data(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    llm = _CaptureLLM(triage)
    empty = _wellbeing_summary(active_minutes=0)
    empty["totals"]["active_seconds"] = 0
    with patch("app.domains.wellbeing.service.summary", new=AsyncMock(return_value=empty)):
        await _extract(db, sample_user.id, "scrolled too much today", llm)

    assert "active_minutes" not in llm.systems[0]


@pytest.mark.asyncio
async def test_pipeline_swallows_wellbeing_errors(db, sample_user):
    triage = TriageResult(has_journal_reflection=True, has_goal_progress=True)
    llm = _CaptureLLM(triage)
    with patch(
        "app.domains.wellbeing.service.summary",
        new=AsyncMock(side_effect=RuntimeError("boom")),
    ):
        # Must not raise; the extraction run still completes.
        result = await _extract(db, sample_user.id, "scrolled today", llm)

    assert result.items == []
    assert "active_minutes" not in llm.systems[0]
