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
                    "parsed_data": {"priority": 3},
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

    triage = TriageResult(has_tasks=True, has_fitness=True)
    goals = [{"id": "g1", "name": "Run 5k", "description": "Run 5k under 25 min"}]

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(extract_json)):
        result = await engine.extract_from_triage(
            "Went for a run. Need to call amma.", triage, goals
        )
        assert isinstance(result, FullExtractionResult)
        assert len(result.items) == 2
        assert result.items[0].type == "task"
        assert result.items[1].type == "workout"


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
                {"type": "task", "body_text": "Call amma", "parsed_data": {"priority": 3}},
                {
                    "type": "sleep",
                    "body_text": "Slept at midnight",
                    "parsed_data": {"bed_time": "00:00"},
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
            "parsed_data": {"priority": 4, "due_date": "2026-05-02"},
            "goal_id": None,
        }
    )

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(reparse_json)):
        result = await engine.reparse("Call amma at 8pm, high priority", goals=[])
        assert result.type == "task"
        assert result.parsed_data["priority"] == 4
