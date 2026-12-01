"""The typed extraction pipeline (replaces the deleted ``ExtractionEngine``).

The old engine fanned out to per-domain extractors and returned untyped items;
the pipeline is one triage call plus one extraction call, and every item it
returns has already passed the typed item schema (``app.ai.extraction_items``).
These tests pin the behaviour the deleted engine tests covered — one extraction
call, triage domain selection, no-domain short-circuit, delta-target rendering,
reparse, prompt rules — plus the new boundary: a malformed or invented item is
dropped, never raised.

The prompt text itself is unchanged by phase B of #311 (ADR-0040 owns extraction
quality); the prompt-shape assertions below are kept from the engine tests.
"""

from __future__ import annotations

import json
import logging
from datetime import date

import pytest

from app.ai.extraction_items import TYPED_ITEM_MODELS
from app.ai.extraction_pipeline import extract_items, extract_meal_items, reparse_item
from app.ai.prompts import extraction_prompt
from app.ai.schemas import FullExtractionResult

TODAY = date(2026, 5, 15)

_TRIAGE_TASKS_AND_FITNESS = {
    "has_tasks": True,
    "has_fitness": True,
    "has_nutrition": False,
    "has_sleep": False,
    "has_events": False,
}

_REFLEXIVE_TRIAGE = {
    "has_tasks": False,
    "has_fitness": False,
    "has_nutrition": False,
    "has_sleep": True,
    "has_events": False,
    "has_goal_progress": True,
}

_NO_DOMAINS_TRIAGE = {key: False for key in _TRIAGE_TASKS_AND_FITNESS}


def _item(**overrides) -> dict:
    item = {
        "type": "task",
        "body_text": "Call amma",
        "parsed_data": {"title": "Call amma", "priority": 3},
        "goal_id": None,
        "confidence": 0.9,
    }
    item.update(overrides)
    return item


class _QueueLLM:
    """A scripted ``LLMClient``: parse each queued JSON into the requested model."""

    def __init__(self, *responses: dict | str):
        self.queue = [
            json.dumps(response) if isinstance(response, dict) else response
            for response in responses
        ]
        self.calls: list[dict] = []

    async def complete(self, user, *, response_model, system_prompt=None, temperature=None):
        self.calls.append(
            {
                "user": user,
                "system": system_prompt or "",
                "response_model": response_model,
            }
        )
        if not self.queue:
            raise AssertionError(f"unexpected LLM call #{len(self.calls)}")
        return response_model.model_validate_json(self.queue.pop(0))


async def test_triage_selects_domains_and_items_are_typed():
    llm = _QueueLLM(
        _TRIAGE_TASKS_AND_FITNESS,
        {
            "items": [
                _item(
                    parsed_data={
                        "title": "Call amma",
                        "priority": 3,
                        "effort_level": "light",
                        "effort_category": "social",
                        "estimated_minutes": 15,
                        "ai_reasoning": "Short call",
                    }
                ),
                _item(
                    type="workout",
                    body_text="Went for a 5k run",
                    parsed_data={
                        "log_type": "workout",
                        "exercise_name": "running",
                        "duration_minutes": 30,
                    },
                ),
            ]
        },
    )
    goals = [{"id": "g1", "name": "Run 5k", "description": "Run 5k under 25 min"}]

    result = await extract_items(
        None, "u1", "Went for a run. Need to call amma.", goals=goals, today=TODAY, llm=llm
    )

    assert isinstance(result, FullExtractionResult)
    assert [item.type for item in result.items] == ["task", "workout"]
    assert result.items[0].parsed_data["effort_category"] == "social"
    assert result.items[0].parsed_data["title"] == "Call amma"
    # Journal extraction is two LLM calls: triage + one extraction pass. There
    # is no per-domain fan-out and no separate task-parse pass.
    assert len(llm.calls) == 2
    assert llm.calls[0]["response_model"].__name__ == "TriageResult"
    assert llm.calls[1]["response_model"].__name__ == "FullExtractionResult"
    assert "Run 5k" in llm.calls[1]["system"]


async def test_mood_mentions_extract_nothing_while_meals_and_workouts_still_do():
    """#550: mood logging is gone. The prompt no longer offers mood/mental, and an
    item the model still invents is dropped at the typed boundary, so it can never
    become a suggestion or a mental log."""
    llm = _QueueLLM(
        {"has_fitness": True, "has_nutrition": True, "has_mental": True},
        {
            "items": [
                _item(
                    type="mood",
                    body_text="Felt calm and happy",
                    parsed_data={"session_type": "mood", "mood_score": 4},
                ),
                _item(
                    type="mental",
                    body_text="Meditated 10 minutes",
                    parsed_data={"session_type": "meditation", "duration_minutes": 10},
                ),
                _item(
                    type="meal",
                    body_text="200g paneer",
                    parsed_data={
                        "meal_type": "lunch",
                        "date": "2026-05-15",
                        "description": "200g paneer",
                        "ingredients": [
                            {"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"}
                        ],
                    },
                ),
                _item(
                    type="workout",
                    body_text="Went for a 5k run",
                    parsed_data={
                        "log_type": "workout",
                        "exercise_name": "running",
                        "duration_minutes": 30,
                    },
                ),
            ]
        },
    )

    result = await extract_items(
        None,
        "u1",
        "Felt calm and happy. Meditated. Ate 200g paneer. Went for a run.",
        today=TODAY,
        llm=llm,
    )

    assert [item.type for item in result.items] == ["meal", "workout"]
    assert "has_mental," not in llm.calls[0]["system"]
    assert '"mood"' not in llm.calls[1]["system"]
    assert '"mental"' not in llm.calls[1]["system"]


async def test_no_domains_short_circuits_before_extraction():
    llm = _QueueLLM(_NO_DOMAINS_TRIAGE)
    result = await extract_items(None, "u1", "Nothing happened today.", today=TODAY, llm=llm)
    assert result.items == []
    assert len(llm.calls) == 1  # triage only


async def test_invented_type_is_dropped_not_raised(caplog):
    llm = _QueueLLM(
        _TRIAGE_TASKS_AND_FITNESS,
        {"items": [_item(type="journal_reflection", body_text="A good day")]},
    )
    with caplog.at_level(logging.WARNING, logger="app.ai.extraction_items"):
        result = await extract_items(None, "u1", "A good day", today=TODAY, llm=llm)

    assert result.items == []
    assert "unknown type" in caplog.text.lower()


async def test_malformed_item_is_dropped_and_the_rest_survive(caplog):
    """One bad item costs that item; it must never abort the run."""
    llm = _QueueLLM(
        _TRIAGE_TASKS_AND_FITNESS,
        {
            "items": [
                # weight without weight_kg cannot satisfy WeightLogCreate
                _item(
                    type="weight", body_text="Weighed myself", parsed_data={"date": "2026-05-15"}
                ),
                _item(),
            ]
        },
    )
    with caplog.at_level(logging.WARNING, logger="app.ai.extraction_items"):
        result = await extract_items(None, "u1", "Weighed myself. Call amma.", today=TODAY, llm=llm)

    assert [item.type for item in result.items] == ["task"]
    assert "typed validation" in caplog.text.lower()


async def test_a_reflection_routes_to_goal_progress_not_tasks():
    llm = _QueueLLM(
        _REFLEXIVE_TRIAGE,
        {
            "items": [
                _item(
                    type="goal_progress",
                    body_text="Made lovely progress on Jarvis today",
                    parsed_data={
                        "sentiment": 5,
                        "note": "Made lovely progress on Jarvis today",
                    },
                    goal_id="g1",
                ),
                _item(
                    type="sleep",
                    body_text="Sleeping now at 2",
                    parsed_data={"bed_time": "02:00"},
                ),
            ]
        },
    )
    goals = [{"id": "g1", "name": "Build Jarvis", "description": "Ship the AI life coach app"}]
    result = await extract_items(
        None, "u1", "Made progress on Jarvis but sleeping late.", goals=goals, today=TODAY, llm=llm
    )
    types = [item.type for item in result.items]
    assert "goal_progress" in types
    assert "task" not in types


async def test_delta_run_renders_full_entry_as_context_and_targets_as_segments():
    llm = _QueueLLM(
        _TRIAGE_TASKS_AND_FITNESS,
        {"items": [_item()]},
    )
    await extract_items(
        None,
        "u1",
        "Call amma.\n\n---\nStill need to call amma.",
        today=TODAY,
        targets=["Still need to call amma."],
        llm=llm,
    )
    user = llm.calls[1]["user"]
    assert "FULL ENTRY (context only" in user
    assert "TARGET SEGMENTS" in user
    assert "### SEGMENT 1" in user
    # A whole-entry target list is normalised to no targets.
    llm2 = _QueueLLM(_TRIAGE_TASKS_AND_FITNESS, {"items": []})
    await extract_items(None, "u1", "Call amma.", today=TODAY, targets=["Call amma."], llm=llm2)
    assert "TARGET SEGMENTS" not in llm2.calls[1]["user"]


async def test_meal_parse_keeps_only_meal_items_and_is_typed():
    llm = _QueueLLM(
        {
            "items": [
                _item(
                    type="meal",
                    body_text="200g paneer",
                    parsed_data={
                        "meal_type": "lunch",
                        "date": "2026-05-15",
                        "description": "200g paneer",
                        "ingredients": [
                            {"raw_text": "200g paneer", "name": "paneer", "qty": 200, "unit": "g"}
                        ],
                    },
                ),
                _item(),  # a task must not leak from a food description
            ]
        },
    )
    items = await extract_meal_items(None, "u1", "200g paneer", today=TODAY, llm=llm)
    assert [item.type for item in items] == ["meal"]


async def test_reparse_single_item():
    llm = _QueueLLM(
        {
            "type": "task",
            "body_text": "Call amma at 8pm, high priority",
            "parsed_data": {
                "title": "Call amma",
                "priority": 4,
                "scheduled_time": "20:00",
                "effort_category": "social",
                "ai_reasoning": "explicit high priority",
            },
            "goal_id": None,
            "confidence": 0.9,
        }
    )
    result = await reparse_item(None, "u1", "Call amma at 8pm, high priority", today=TODAY, llm=llm)
    assert result.type == "task"
    assert result.parsed_data["priority"] == 4
    assert len(llm.calls) == 1  # parsed_data comes directly from the LLM


async def test_reparse_rejects_an_invented_type():
    llm = _QueueLLM(
        {
            "type": "journal_reflection",
            "body_text": "A good day",
            "parsed_data": {},
            "goal_id": None,
            "confidence": 0.9,
        }
    )
    with pytest.raises(ValueError, match="Unknown extraction type"):
        await reparse_item(None, "u1", "A good day", today=TODAY, llm=llm)


# ---------------------------------------------------------------------------
# Prompt-shape tests kept from the engine suite
# ---------------------------------------------------------------------------


def test_meal_rules_in_prompt():
    system, _ = extraction_prompt("paneer bhurji", {"has_nutrition": True}, [], today=TODAY)
    assert "ingredients" in system
    assert "food_hint" in system
    assert "is_cheat_meal" in system


def test_milestone_rules_in_prompt():
    system, _ = extraction_prompt("first pull-up", {"has_fitness": True}, [], today=TODAY)
    assert "fitness_milestone" in system
    assert "first time" in system


def test_extraction_prompt_includes_active_learnings_context():
    system, _ = extraction_prompt(
        "I skipped because I did not have a full hour.",
        {"has_journal_reflection": True},
        goals=[],
        today=None,
        active_learnings=[
            {
                "id": "learn-1",
                "title": "Don't put a high bar to start",
                "lesson": "A 30 minute start is still useful momentum.",
                "trigger_pattern": "Waiting for a perfect 1 hour session.",
                "reframe": "Starting small beats skipping.",
                "jarvis_reminder": "Suggest a shorter recovery block.",
                "recent_evidence": [
                    {
                        "polarity": "followed",
                        "summary": "Did 30 minutes and got moving.",
                        "occurred_on": "2026-06-28",
                    }
                ],
            }
        ],
    )
    assert "Active learnings" in system
    assert "learning_evidence" in system
    assert "Don't put a high bar to start" in system
    assert "followed | drifted | noticed" in system


def test_non_journal_extraction_prompt_omits_learning_guidance():
    system, _ = extraction_prompt(
        "Need to call amma tomorrow.",
        {"has_tasks": True},
        goals=[],
        today=None,
        active_learnings=[{"id": "learn-1", "title": "Don't put a high bar to start"}],
    )
    assert "Active learnings" not in system
    assert '"learning"' not in system
    assert '"learning_evidence"' not in system


def test_every_materializer_type_has_a_typed_input_model():
    """The capability/domain input models the materializer validates against."""
    from app.domains.events.schemas import GenericEventCreate
    from app.domains.fitness.schemas import FitnessCreate, WeightLogCreate
    from app.domains.goals.schemas import GoalProgressCreate
    from app.domains.learnings.schemas import LearningCreate
    from app.domains.nutrition.schemas import NutritionCreate
    from app.domains.sleep.schemas import SleepLogCreate
    from app.domains.tasks.schemas import TaskCreate

    assert TYPED_ITEM_MODELS["task"] is TaskCreate
    assert TYPED_ITEM_MODELS["meal"] is NutritionCreate
    assert TYPED_ITEM_MODELS["workout"] is FitnessCreate
    assert TYPED_ITEM_MODELS["weight"] is WeightLogCreate
    assert TYPED_ITEM_MODELS["sleep"] is SleepLogCreate
    assert "mental" not in TYPED_ITEM_MODELS
    assert "mood" not in TYPED_ITEM_MODELS
    assert TYPED_ITEM_MODELS["event"] is GenericEventCreate
    assert TYPED_ITEM_MODELS["goal_progress"] is GoalProgressCreate
    assert TYPED_ITEM_MODELS["learning"] is LearningCreate
