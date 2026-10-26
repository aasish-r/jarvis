import json
from unittest.mock import AsyncMock, patch

import pytest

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


# --- T9 (#245): quick-add recognises a repeat rule, additively ---------------


async def _parse(content: dict, text: str):
    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(content))):
        from app.ai.llm import LiteLLMClient

        parser = TaskParser(LiteLLMClient(model="test", api_key="test"))
        return await parser.parse(text, goals=[])


def _base_parsed(**overrides) -> dict:
    """A normal parse response; the repeat key is what each test varies."""
    parsed = {
        "title": "Work out",
        "priority": 3,
        "due_date": None,
        "scheduled_date": None,
        "scheduled_time": None,
        "estimated_minutes": 30,
        "effort_level": "medium",
        "effort_category": "exercise",
        "goal_id": None,
        "ai_reasoning": "schedule language present",
    }
    parsed.update(overrides)
    return parsed


@pytest.mark.parametrize(
    ("text", "llm_repeat", "expected"),
    [
        # The three anchor phrases from the spec.
        (
            "work out every day",
            {"freq": "daily"},
            {
                "freq": "daily",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "meditate every day",
            {"freq": "daily", "interval": 1},
            {
                "freq": "daily",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "pay rent on the 1st",
            {"freq": "monthly", "month_day": 1},
            {
                "freq": "monthly",
                "interval": 1,
                "weekdays": None,
                "month_day": 1,
                "until": None,
                "count": None,
            },
        ),
        # A weekday routine carries its mask through unchanged.
        (
            "meditate on weekdays",
            {"freq": "weekly", "weekdays": [0, 1, 2, 3, 4]},
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 1, 2, 3, 4],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        # An end condition is preserved; unrelated fields still parse.
        (
            "meditate every day until June 30",
            {"freq": "daily", "until": "2026-06-30", "count": None},
            {
                "freq": "daily",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": "2026-06-30",
                "count": None,
            },
        ),
    ],
)
async def test_parse_exposes_the_schedule_language_as_an_optional_repeat(
    text, llm_repeat, expected
):
    result = await _parse(_base_parsed(repeat=llm_repeat), text)

    assert result.repeat == expected
    # Additive: every field that already parsed is unchanged.
    assert result.title == "Work out"
    assert result.estimated_minutes == 30
    assert result.effort_category == "exercise"


@pytest.mark.parametrize(
    ("text", "llm_repeat", "expected"),
    [
        # "N times a week" becomes N spread fixed days (free-day quotas are #205);
        # the create sheet shows the days so the user can change them.
        (
            "work out three times a week",
            None,
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 2, 4],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "run two times a week",
            {"freq": "daily"},
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [1, 4],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "run twice a week",
            None,
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [1, 4],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "read 4x per week",
            None,
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 2, 4, 6],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "swim five times each week",
            None,
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 1, 2, 3, 4],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        # The deterministic phrase keeps an end bound the model parsed.
        (
            "study three times a week until 2026-12-01",
            {"freq": "weekly", "weekdays": [0, 1, 2], "until": "2026-12-01"},
            {
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 2, 4],
                "month_day": None,
                "until": "2026-12-01",
                "count": None,
            },
        ),
    ],
)
async def test_count_per_week_language_plans_spread_fixed_days(text, llm_repeat, expected):
    result = await _parse(_base_parsed(repeat=llm_repeat), text)

    assert result.repeat == expected
    # Everything else still parses exactly as before.
    assert result.title == "Work out"
    assert result.estimated_minutes == 30


async def test_parse_without_schedule_language_has_no_repeat_and_is_unchanged():
    result = await _parse(_base_parsed(title="Call amma"), "call amma tomorrow ~15m")

    assert result.repeat is None
    assert result.title == "Call amma"
    assert result.estimated_minutes == 30


@pytest.mark.parametrize(
    ("bad_repeat", "expected"),
    [
        # Unsupported frequency: the draft keeps the task, the repeat is dropped
        # so quick-add never blocks — the user can add one in the Repeat row.
        ({"freq": "fortnightly"}, None),
        # Weekly with no days is unusable as a rule.
        ({"freq": "weekly", "weekdays": []}, None),
        # Monthly without a valid day of month is unusable.
        ({"freq": "monthly", "month_day": 40}, None),
        ({"freq": "monthly"}, None),
        # Minor bad numbers degrade to the editor's defaults instead of failing.
        (
            {"freq": "daily", "interval": 0, "until": "not-a-date"},
            {
                "freq": "daily",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
    ],
)
async def test_malformed_schedule_language_degrades_to_an_editable_draft(bad_repeat, expected):
    result = await _parse(_base_parsed(repeat=bad_repeat), "work out every whenever")

    assert result.repeat == expected
    assert result.title == "Work out"


def test_parse_prompt_documents_the_optional_repeat_rule():
    from app.ai.task_parser import TASK_PARSE_SYSTEM

    for token in (
        "repeat",
        "daily",
        "weekly",
        "monthly",
        "weekdays",
        "month_day",
        "times a week",
    ):
        assert token in TASK_PARSE_SYSTEM


async def test_parse_route_exposes_the_optional_repeat_additively(client, monkeypatch):
    from app.ai.schemas import ParsedRepeat, ParsedTask

    res = await client.post(
        "/api/auth/register",
        json={
            "email": "quickadd@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}

    class FakeParser:
        def __init__(self, llm):
            pass

        async def parse(self, text, goals, today):
            return ParsedTask(title="Work out", repeat=ParsedRepeat(freq="daily"))

    monkeypatch.setattr("app.domains.tasks.router.TaskParser", FakeParser)

    res = await client.post(
        "/api/tasks/parse", json={"text": "work out every day"}, headers=headers
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["title"] == "Work out"
    assert body["repeat"] == {
        "freq": "daily",
        "interval": 1,
        "weekdays": None,
        "month_day": None,
        "until": None,
        "count": None,
    }
