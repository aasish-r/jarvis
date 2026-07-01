import json
from unittest.mock import AsyncMock, patch

from app.ai.task_parser import TaskParser


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_parse_simple_task():
    parsed = {
        "title": "Call amma",
        "priority": 3,
        "due_date": "2026-05-07",
        "scheduled_date": "2026-05-07",
        "scheduled_time": "18:00",
        "estimated_minutes": 15,
        "effort_level": "light",
        "effort_category": "social",
        "goal_id": None,
        "ai_reasoning": "Parsed 'tomorrow evening' as May 7 18:00, duration from '~15min'",
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(parsed))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("call amma tomorrow evening ~15min", goals=[])

    assert result.title == "Call amma"
    assert result.estimated_minutes == 15
    assert result.effort_level == "light"
    assert result.effort_category == "social"


async def test_parse_with_goal_matching():
    goals = [
        {
            "id": "goal-1",
            "name": "Learn music",
            "description": "Start learning Carnatic vocals",
            "life_area": "work",
        }
    ]
    parsed = {
        "title": "Research Carnatic vocal teachers",
        "priority": 3,
        "due_date": None,
        "scheduled_date": None,
        "scheduled_time": None,
        "estimated_minutes": 60,
        "effort_level": "medium",
        "effort_category": "deep_work",
        "goal_id": "goal-1",
        "ai_reasoning": "Matches 'Learn music' goal — research step",
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(parsed))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("research carnatic vocal teachers near bangalore", goals=goals)

    assert result.goal_id == "goal-1"
    assert result.effort_category == "deep_work"


async def test_parse_defaults_life_area_from_matching_goal():
    goals = [
        {
            "id": "goal-1",
            "name": "Learn music",
            "description": "Start learning Carnatic vocals",
            "life_area": "work",
        }
    ]
    parsed = {
        "title": "Research Carnatic vocal teachers",
        "priority": 3,
        "due_date": None,
        "scheduled_date": None,
        "scheduled_time": None,
        "estimated_minutes": 60,
        "effort_level": "medium",
        "effort_category": "deep_work",
        "goal_id": "goal-1",
        "ai_reasoning": "Matches 'Learn music' goal — research step",
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(parsed))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("research carnatic vocal teachers near bangalore", goals=goals)

    assert result.life_area == "work"
