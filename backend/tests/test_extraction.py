import json
from unittest.mock import AsyncMock, patch

from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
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
                    "parsed_data": {},
                    "goal_id": None,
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
                },
            ]
        }
    )
    task_parse_json = json.dumps(
        {
            "title": "Call amma",
            "priority": 3,
            "due_date": None,
            "scheduled_date": None,
            "scheduled_time": None,
            "estimated_minutes": 15,
            "effort_level": "light",
            "effort_category": "social",
            "goal_id": None,
            "ai_reasoning": "Short call",
        }
    )

    triage = TriageResult(has_tasks=True, has_fitness=True)
    goals = [{"id": "g1", "name": "Run 5k", "description": "Run 5k under 25 min"}]

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(task_parse_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.extract_from_triage(
            "Went for a run. Need to call amma.", triage, goals
        )
        assert isinstance(result, FullExtractionResult)
        assert len(result.items) == 2
        assert result.items[0].type == "task"
        assert result.items[1].type == "workout"
        # Task item is post-processed by TaskParser: parsed_data is replaced.
        assert result.items[0].parsed_data["title"] == "Call amma"
        assert result.items[0].parsed_data["effort_category"] == "social"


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
                {"type": "task", "body_text": "Call amma", "parsed_data": {}},
                {
                    "type": "sleep",
                    "body_text": "Slept at midnight",
                    "parsed_data": {"bed_time": "00:00"},
                },
            ]
        }
    )
    task_parse_json = json.dumps(
        {
            "title": "Call amma",
            "priority": 3,
            "due_date": None,
            "scheduled_date": None,
            "scheduled_time": None,
            "estimated_minutes": 15,
            "effort_level": "light",
            "effort_category": "social",
            "goal_id": None,
            "ai_reasoning": "default",
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(triage_json)
        if call_count == 2:
            return _mock_llm_response(extract_json)
        return _mock_llm_response(task_parse_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.run("Journal text", goals=[])
        assert len(result.items) == 2
        # triage + extract + task parse for the single task item
        assert call_count == 3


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
            "parsed_data": {},
            "goal_id": None,
        }
    )
    task_parse_json = json.dumps(
        {
            "title": "Call amma",
            "priority": 4,
            "due_date": "2026-05-02",
            "scheduled_date": None,
            "scheduled_time": "20:00",
            "estimated_minutes": 15,
            "effort_level": "light",
            "effort_category": "social",
            "goal_id": None,
            "ai_reasoning": "explicit high priority",
        }
    )

    call_count = 0

    async def mock_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _mock_llm_response(reparse_json)
        return _mock_llm_response(task_parse_json)

    with patch("app.ai.llm.acompletion", side_effect=mock_acompletion):
        result = await engine.reparse("Call amma at 8pm, high priority", goals=[])
        assert result.type == "task"
        # Reparse flow now runs the task through TaskParser too.
        assert result.parsed_data["priority"] == 4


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
                },
                {
                    "type": "sleep",
                    "body_text": "Sleeping now at 2",
                    "parsed_data": {"bed_time": "02:00"},
                    "goal_id": None,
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
