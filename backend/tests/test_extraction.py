import json
import logging
from unittest.mock import AsyncMock, patch

from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.ai.prompts import extraction_prompt
from app.ai.schemas import FullExtractionResult, TriageResult


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_triage_identifies_domains():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": True,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        result = await engine.triage("Went for a run. Need to call amma.")
        assert isinstance(result, TriageResult)
        assert result.has_tasks is True
        assert result.has_fitness is True
        assert result.has_nutrition is False


async def test_extract_returns_items():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {
                        "title": "Call amma",
                        "priority": 3,
                        "scheduled_date": None,
                        "effort_level": "light",
                        "effort_category": "social",
                        "estimated_minutes": 15,
                        "ai_reasoning": "Short call",
                    },
                    "goal_id": None,
                    "confidence": 0.9,
                },
                {
                    "type": "workout",
                    "body_text": "Went for a 5k run",
                    "parsed_data": {
                        "log_type": "workout",
                        "exercise_name": "running",
                        "duration_minutes": 30,
                    },
                    "goal_id": None,
                    "confidence": 0.9,
                },
            ]
        }
    )

    triage = TriageResult(has_tasks=True, has_fitness=True)
    goals = [{"id": "g1", "name": "Run 5k", "description": "Run 5k under 25 min"}]

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)) as mock:
        result = await engine.extract_from_triage(
            "Went for a run. Need to call amma.", triage, goals
        )
        assert isinstance(result, FullExtractionResult)
        assert len(result.items) == 2
        assert result.items[0].type == "task"
        assert result.items[1].type == "workout"
        assert result.items[0].parsed_data["title"] == "Call amma"
        assert result.items[0].parsed_data["effort_category"] == "social"
        # Journal extraction is a single LLM call — no separate task-parse pass.
        assert mock.call_count == 1


async def test_full_pipeline():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps(
        {
            "has_tasks": True,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
        }
    )
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {
                        "title": "Call amma",
                        "priority": 3,
                        "effort_category": "social",
                    },
                    "confidence": 0.9,
                },
                {
                    "type": "sleep",
                    "body_text": "Slept at midnight",
                    "parsed_data": {"bed_time": "00:00"},
                    "confidence": 0.9,
                },
            ]
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.run("Journal text", goals=[])
        assert len(result.items) == 2
        # Journal pipeline is two LLM calls: triage + single extraction pass.
        assert call_count == 2


async def test_triage_all_false_skips_extraction():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": False,
            "has_mental": False,
            "has_events": False,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)) as mock:
        result = await engine.run("Nothing happened today.", goals=[])
        assert len(result.items) == 0
        assert mock.call_count == 1  # only triage, no extraction


async def test_reparse_single_item():
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    reparse_json = json.dumps(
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

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)) as mock:
        result = await engine.reparse("Call amma at 8pm, high priority", goals=[])
        assert result.type == "task"
        assert result.parsed_data["priority"] == 4
        # Reparse is a single LLM call — parsed_data comes directly from the LLM.
        assert mock.call_count == 1


async def test_triage_reflection_does_not_flag_tasks():
    """A reflective statement about past progress should not trigger has_tasks."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps(
        {
            "has_tasks": False,
            "has_fitness": False,
            "has_nutrition": False,
            "has_sleep": True,
            "has_mental": False,
            "has_events": False,
            "has_goal_progress": True,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(triage_json)):
        result = await engine.triage(
            "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2."
        )
        assert result.has_tasks is False
        assert result.has_sleep is True
        assert result.has_goal_progress is True


async def test_extract_goal_progress_item():
    """Goal progress reflections should produce goal_progress items, not tasks."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "goal_progress",
                    "body_text": "Made lovely progress on Jarvis today",
                    "parsed_data": {"sentiment": 5, "note": "Made lovely progress on Jarvis today"},
                    "goal_id": "g1",
                    "confidence": 0.9,
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
                    "confidence": 0.9,
                },
            ]
        }
    )

    triage = TriageResult(has_sleep=True, has_goal_progress=True)
    goals = [{"id": "g1", "name": "Build Jarvis", "description": "Ship the AI life coach app"}]

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)):
        result = await engine.extract_from_triage(
            "Made lovely progress on Jarvis today but sleeping very late. Sleeping now at 2.",
            triage,
            goals,
        )
        assert len(result.items) == 2
        types = [item.type for item in result.items]
        assert "goal_progress" in types
        assert "task" not in types


def test_judge_decision_schema_shape():
    from app.ai.schemas import JudgeDecision, JudgeResult

    d = JudgeDecision(new_index=0, match_id=None, merge_preferred=None)
    assert d.new_index == 0
    assert d.match_id is None
    assert d.merge_preferred is None

    d2 = JudgeDecision(new_index=1, match_id="abc", merge_preferred="new")
    assert d2.merge_preferred == "new"

    result = JudgeResult(decisions=[d, d2])
    assert len(result.decisions) == 2


def test_meal_rules_in_prompt():
    from datetime import date

    from app.ai.prompts import extraction_prompt

    triaged = {"has_nutrition": True}
    system, _ = extraction_prompt("paneer bhurji", triaged, [], today=date(2026, 5, 15))
    assert "ingredients" in system
    assert "food_hint" in system
    assert "is_cheat_meal" in system


def test_milestone_rules_in_prompt():
    from datetime import date

    from app.ai.prompts import extraction_prompt

    triaged = {"has_fitness": True}
    system, _ = extraction_prompt("first pull-up", triaged, [], today=date(2026, 5, 15))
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
        active_learnings=[
            {
                "id": "learn-1",
                "title": "Don't put a high bar to start",
                "lesson": "A 30 minute start is still useful momentum.",
            }
        ],
    )
    assert "Active learnings" not in system
    assert '"learning"' not in system
    assert '"learning_evidence"' not in system


def test_suggestion_judge_prompt_shape():
    from app.ai.prompts import suggestion_judge_prompt

    existing = [
        {
            "id": "a",
            "type": "task",
            "status": "pending",
            "body_text": "Call amma",
            "parsed_data": {"title": "Call amma", "priority": 3},
        }
    ]
    new_items = [
        {
            "index": 0,
            "type": "task",
            "body_text": "Phone amma tonight",
            "parsed_data": {"title": "Phone amma", "priority": 3},
        }
    ]

    system, user = suggestion_judge_prompt(existing, new_items)
    # System prompt mentions the core contract
    assert "duplicate" in system.lower() or "same" in system.lower()
    assert "match_id" in system
    assert "merge_preferred" in system
    assert "new_index" in system
    # User prompt embeds both lists as JSON
    assert "Call amma" in user
    assert "Phone amma tonight" in user


# ---------------------------------------------------------------------------
# Orchestrator fan-out tests (Task 12)
# ---------------------------------------------------------------------------


class _StubLLM:
    def __init__(self, *args, **kwargs):
        pass

    async def complete(self, *args, **kwargs):
        return None  # not used; extractors are mocked


async def test_orchestrator_fans_out_to_meal_and_generic():
    from app.ai.schemas import ExtractedItem

    engine = ExtractionEngine(_StubLLM())
    engine.triage = AsyncMock(return_value=TriageResult(has_nutrition=True, has_tasks=True))
    engine.meal_extractor.extract = AsyncMock(
        return_value=FullExtractionResult(
            items=[ExtractedItem(type="meal", body_text="paneer", parsed_data={}, confidence=0.9)]
        )
    )
    engine.generic_extractor.extract = AsyncMock(
        return_value=FullExtractionResult(
            items=[ExtractedItem(type="task", body_text="call mom", parsed_data={}, confidence=0.9)]
        )
    )
    result = await engine.run("paneer for lunch and call mom")
    types = sorted(i.type for i in result.items)
    assert types == ["meal", "task"]


async def test_orchestrator_skips_meal_when_no_nutrition():
    from app.ai.schemas import ExtractedItem

    engine = ExtractionEngine(_StubLLM())
    engine.triage = AsyncMock(return_value=TriageResult(has_tasks=True))
    engine.meal_extractor.extract = AsyncMock()
    engine.generic_extractor.extract = AsyncMock(
        return_value=FullExtractionResult(
            items=[ExtractedItem(type="task", body_text="x", parsed_data={}, confidence=0.9)]
        )
    )
    await engine.run("call amma")
    engine.meal_extractor.extract.assert_not_called()
    engine.generic_extractor.extract.assert_called_once()


async def test_orchestrator_returns_empty_on_empty_triage():
    engine = ExtractionEngine(_StubLLM())
    engine.triage = AsyncMock(return_value=TriageResult())
    result = await engine.run("nothing notable")
    assert result.items == []


async def test_run_with_targets_uses_full_entry_as_context_and_segments_as_targets():
    """A delta run keeps the full entry as context but targets only the segments."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)

    triage_json = json.dumps({"has_tasks": True})
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"title": "Call amma"},
                    "confidence": 0.9,
                }
            ]
        }
    )

    prompts: list[str] = []

    async def mock_acompletion(**kwargs):
        prompts.append(kwargs["messages"][-1]["content"])
        if len(prompts) == 1:
            return _mock_llm_response(triage_json)
        return _mock_llm_response(extract_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.run("First.\n\n---\nCall amma.", goals=[], targets=["Call amma."])

    assert len(result.items) == 1
    assert len(prompts) == 2  # triage + the generic extractor's delta run
    extraction_user = prompts[1]
    assert "FULL ENTRY (context only — do NOT extract from this):" in extraction_user
    assert "First.\n\n---\nCall amma." in extraction_user
    assert "TARGET SEGMENTS — extract ONLY from these (verbatim, in order):" in extraction_user
    assert "### SEGMENT 1\nCall amma." in extraction_user
    assert "### SEGMENT 2" not in extraction_user


# ---------------------------------------------------------------------------
# Unknown item types from the LLM must never abort an extraction run
# ---------------------------------------------------------------------------


class _MessageListHandler(logging.Handler):
    """Collects rendered messages from a logger directly.

    ``caplog`` on the root logger is not reliable here: the alembic migration
    tests earlier in the suite run ``fileConfig(disable_existing_loggers=True)``,
    which leaves loggers disabled for later tests on the same xdist worker. A
    handler on the target logger plus ``disabled = False`` keeps this assertion
    independent of suite ordering and worker distribution.
    """

    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


async def test_orchestrator_drops_unknown_item_type():
    """One hallucinated type costs only that item, not the whole run.

    Prod 2026-10-26: the model echoed the triage flag ``journal_reflection``
    back as an item type; the journal run then died with
    ``ValueError: Unknown extraction type`` and the manual rebuild 500'd.
    """
    from app.ai.schemas import ExtractedItem

    engine = ExtractionEngine(_StubLLM())
    engine.triage = AsyncMock(return_value=TriageResult(has_tasks=True))
    engine.generic_extractor.extract = AsyncMock(
        return_value=FullExtractionResult(
            items=[
                ExtractedItem(
                    type="journal_reflection",
                    body_text="a reflection",
                    parsed_data={},
                    confidence=0.9,
                ),
                ExtractedItem(
                    type="task",
                    body_text="call mom",
                    parsed_data={"title": "call mom"},
                    confidence=0.9,
                ),
            ]
        )
    )

    extraction_logger = logging.getLogger("app.ai.extraction")
    handler = _MessageListHandler()
    previous_handlers = extraction_logger.handlers[:]
    previous_level = extraction_logger.level
    previous_propagate = extraction_logger.propagate
    previous_disabled = extraction_logger.disabled
    extraction_logger.handlers = [handler]
    extraction_logger.setLevel(logging.INFO)
    extraction_logger.propagate = False
    extraction_logger.disabled = False
    try:
        result = await engine.run("call mom and reflect")
    finally:
        extraction_logger.handlers = previous_handlers
        extraction_logger.setLevel(previous_level)
        extraction_logger.propagate = previous_propagate
        extraction_logger.disabled = previous_disabled

    assert [item.type for item in result.items] == ["task"]
    assert "journal_reflection" in "\n".join(handler.messages)


async def test_extract_from_triage_drops_unknown_item_type():
    """The legacy single-call path applies the same guard."""
    client = LiteLLMClient(model="test-model")
    engine = ExtractionEngine(client)
    extract_json = json.dumps(
        {
            "items": [
                {
                    "type": "task",
                    "body_text": "Call amma",
                    "parsed_data": {"title": "Call amma"},
                    "confidence": 0.9,
                },
                {
                    "type": "journal_reflection",
                    "body_text": "a reflection",
                    "parsed_data": {},
                    "confidence": 0.9,
                },
            ]
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)):
        result = await engine.extract_from_triage(
            "Call amma and reflect.", TriageResult(has_tasks=True), []
        )

    assert [item.type for item in result.items] == ["task"]


def test_unknown_item_type_is_not_offered_by_the_prompt():
    """The guard's vocabulary and the prompt must agree."""
    from app.ai.prompts import EXTRACTION_ITEM_TYPES

    assert "journal_reflection" not in EXTRACTION_ITEM_TYPES
    assert "task" in EXTRACTION_ITEM_TYPES
    assert "learning_evidence" in EXTRACTION_ITEM_TYPES
