import json
from unittest.mock import AsyncMock, patch

from app.ai.week_planner import WeekPlanner


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_plan_distributes_tasks():
    plan = {
        "week_summary": "Front-loaded admin tasks.",
        "arrangements": [
            {
                "task_id": "task-1",
                "suggested_date": "2026-05-06",
                "suggested_time": None,
                "reasoning": "Due tomorrow, high priority",
            },
            {
                "task_id": "task-2",
                "suggested_date": "2026-05-07",
                "suggested_time": None,
                "reasoning": "Medium effort deep work — mid-week slot",
            },
        ],
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(plan))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        planner = WeekPlanner(llm)
        result = await planner.plan(
            backlog_tasks=[
                {
                    "id": "task-1",
                    "title": "Pay rent",
                    "priority": 1,
                    "effort_level": "light",
                    "effort_category": "admin",
                    "estimated_minutes": 15,
                    "due_date": "2026-05-07",
                    "deferred_count": 0,
                },
                {
                    "id": "task-2",
                    "title": "Research music teachers",
                    "priority": 3,
                    "effort_level": "medium",
                    "effort_category": "deep_work",
                    "estimated_minutes": 60,
                    "due_date": None,
                    "deferred_count": 0,
                },
            ],
            already_scheduled=[],
            week_start="2026-05-04",
            insights=[],
        )

    assert result["week_summary"] == "Front-loaded admin tasks."
    assert len(result["arrangements"]) == 2
    assert result["arrangements"][0]["task_id"] == "task-1"
    assert result["arrangements"][0]["suggested_date"] == "2026-05-06"


async def test_plan_empty_backlog():
    from app.ai.llm import LiteLLMClient

    llm = LiteLLMClient(model="test", api_key="test")
    planner = WeekPlanner(llm)
    result = await planner.plan(
        backlog_tasks=[], already_scheduled=[], week_start="2026-05-04", insights=[]
    )

    assert len(result["arrangements"]) == 0
    assert "No backlog" in result["week_summary"]
