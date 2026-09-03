import json
from unittest.mock import AsyncMock, patch

from app.ai.goal_decomposer import GoalDecomposer
from app.ai.schemas import FullExtractionResult


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


class _CapturingLLM:
    async def complete(self, prompt, **kwargs):
        self.prompt = prompt
        self.system_prompt = kwargs["system_prompt"]
        return FullExtractionResult(items=[])


async def test_decompose_requires_item_confidence():
    llm = _CapturingLLM()

    await GoalDecomposer(llm).decompose([], [], [])

    assert "confidence" in llm.system_prompt


async def test_decompose_generates_suggestions():
    items = {
        "items": [
            {
                "type": "task",
                "body_text": "Research Carnatic vocal teachers near Bangalore",
                "parsed_data": {
                    "priority": 3,
                    "estimated_minutes": 60,
                    "effort_level": "medium",
                    "effort_category": "deep_work",
                    "ai_reasoning": "First step toward learning music — research options",
                },
                "goal_id": "goal-1",
                "confidence": 0.9,
            },
            {
                "type": "task",
                "body_text": "Ask Rahul for driving school recommendations",
                "parsed_data": {
                    "priority": 3,
                    "estimated_minutes": 15,
                    "effort_level": "light",
                    "effort_category": "social",
                    "ai_reasoning": "Quick ask — Rahul mentioned a good school last month",
                },
                "goal_id": "goal-2",
                "confidence": 0.9,
            },
        ]
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(items))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        decomposer = GoalDecomposer(llm)
        result = await decomposer.decompose(
            goals=[
                {"id": "goal-1", "name": "Learn music", "description": "Carnatic vocals"},
                {"id": "goal-2", "name": "Learn driving", "description": "Get license"},
            ],
            existing_tasks=[],
            recent_progress=[],
        )

    assert len(result.items) == 2
    assert result.items[0].goal_id == "goal-1"
    assert result.items[1].goal_id == "goal-2"


async def test_decompose_avoids_duplicate_tasks():
    items = {"items": []}

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(items))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        decomposer = GoalDecomposer(llm)
        result = await decomposer.decompose(
            goals=[{"id": "goal-1", "name": "Learn music", "description": "Carnatic vocals"}],
            existing_tasks=[{"title": "Research Carnatic vocal teachers", "goal_id": "goal-1"}],
            recent_progress=[],
        )

    assert len(result.items) == 0
