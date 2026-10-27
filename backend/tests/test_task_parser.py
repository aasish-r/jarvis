import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.ai.task_parser import TaskParser


def _tool_call_response(arguments: dict | str) -> SimpleNamespace:
    """One non-streaming completion that requests the ``tasks.create`` tool."""
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            id="call_1",
                            function=SimpleNamespace(name="tasks__create", arguments=raw),
                        )
                    ],
                )
            )
        ]
    )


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

    with patch("app.ai.llm.acompletion", return_value=_tool_call_response(parsed)):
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

    with patch("app.ai.llm.acompletion", return_value=_tool_call_response(parsed)):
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

    with patch("app.ai.llm.acompletion", return_value=_tool_call_response(parsed)):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("research carnatic vocal teachers near bangalore", goals=goals)

    assert result.life_area == "work"


# --- T9 (#245): quick-add recognises a repeat rule, additively ---------------


async def _parse(content: dict, text: str):
    with patch("app.ai.llm.acompletion", return_value=_tool_call_response(content)):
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

    # Every echo now carries its cadence, so the date-set shape stays explicit.
    assert result.repeat == {**DATE_SET_CADENCE, **expected}
    # Additive: every field that already parsed is unchanged.
    assert result.title == "Work out"
    assert result.estimated_minutes == 30
    assert result.effort_category == "exercise"


def _quota(target: int, *, until: str | None = None, count: int | None = None) -> dict:
    return {
        "cadence": "quota",
        "period": "week",
        "target_count": target,
        "freq": "weekly",
        "interval": 1,
        "weekdays": None,
        "month_day": None,
        "until": until,
        "count": count,
    }


DATE_SET_CADENCE = {"cadence": "date_set", "period": None, "target_count": None}


@pytest.mark.parametrize(
    ("text", "llm_repeat", "expected"),
    [
        # "N times a week" is now a quota: any N days, no invented weekdays (#272).
        ("work out three times a week", None, _quota(3)),
        # The phrase wins over a wrong model guess (a daily rule here).
        ("run two times a week", {"freq": "daily"}, _quota(2)),
        ("run twice a week", None, _quota(2)),
        ("read 4x per week", None, _quota(4)),
        ("run 3x/week", None, _quota(3)),
        ("run three days a week", None, _quota(3)),
        ("run thrice a week", None, _quota(3)),
        ("swim five times each week", None, _quota(5)),
        # The deterministic phrase keeps an end bound the model parsed.
        (
            "study three times a week until 2026-12-01",
            {"freq": "weekly", "weekdays": [0, 1, 2], "until": "2026-12-01"},
            _quota(3, until="2026-12-01"),
        ),
    ],
)
async def test_count_per_week_language_becomes_a_quota(text, llm_repeat, expected):
    result = await _parse(_base_parsed(repeat=llm_repeat), text)

    assert result.repeat == expected
    # Everything else still parses exactly as before.
    assert result.title == "Work out"
    assert result.estimated_minutes == 30


async def test_named_days_beat_a_bare_count():
    """'Tuesdays and Thursdays twice a week' is a Tue/Thu rule, not a quota."""
    result = await _parse(
        _base_parsed(repeat={"freq": "weekly", "weekdays": [1, 3]}),
        "run tuesdays and thursdays twice a week",
    )

    assert result.repeat == {
        **DATE_SET_CADENCE,
        "freq": "weekly",
        "interval": 1,
        "weekdays": [1, 3],
        "month_day": None,
        "until": None,
        "count": None,
    }


async def test_named_days_are_derived_deterministically_when_the_model_misses_them():
    result = await _parse(_base_parsed(repeat=None), "run monday and friday twice a week")

    assert result.repeat == {
        **DATE_SET_CADENCE,
        "freq": "weekly",
        "interval": 1,
        "weekdays": [0, 4],
        "month_day": None,
        "until": None,
        "count": None,
    }


@pytest.mark.parametrize(
    ("text", "llm_title", "llm_repeat", "expected_title", "repeat"),
    [
        (
            "meditate every day",
            "Meditate every day",
            {"freq": "daily"},
            "Meditate",
            {
                **DATE_SET_CADENCE,
                "freq": "daily",
                "interval": 1,
                "weekdays": None,
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
        (
            "run three times a week",
            "Run 3 times a week",
            None,
            "Run",
            _quota(3),
        ),
        (
            "run three days a week",
            "Run three days a week",
            None,
            "Run",
            _quota(3),
        ),
        (
            "run 3x/week",
            "Run 3x/week",
            None,
            "Run",
            _quota(3),
        ),
        (
            "meditate twice a week",
            "Meditate twice a week",
            None,
            "Meditate",
            _quota(2),
        ),
        (
            "practice guitar on mondays and wednesdays",
            "Practice guitar on mondays and wednesdays",
            {"freq": "weekly", "weekdays": [0, 2]},
            "Practice guitar",
            {
                **DATE_SET_CADENCE,
                "freq": "weekly",
                "interval": 1,
                "weekdays": [0, 2],
                "month_day": None,
                "until": None,
                "count": None,
            },
        ),
    ],
)
async def test_schedule_language_is_stripped_from_the_title(
    text, llm_title, llm_repeat, expected_title, repeat
):
    """The promise is the habit; the title should read like the act, not the schedule."""
    result = await _parse(_base_parsed(title=llm_title, repeat=llm_repeat), text)

    assert result.title == expected_title
    assert result.repeat == repeat


async def test_every_other_day_keeps_its_interval_and_cleans_the_title():
    result = await _parse(
        _base_parsed(title="Stretch every other day", repeat={"freq": "daily", "interval": 2}),
        "stretch every other day",
    )

    assert result.title == "Stretch"
    assert result.repeat is not None
    assert result.repeat["freq"] == "daily"
    assert result.repeat["interval"] == 2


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

    if expected is None:
        assert result.repeat is None
    else:
        assert result.repeat == {**DATE_SET_CADENCE, **expected}
    assert result.title == "Work out"


def test_parse_instruction_documents_the_optional_repeat_rule():
    from app.ai.parse_tools import PARSE_INSTRUCTION
    from app.ai.task_parser import TASK_PARSE_INSTRUCTION

    # The tool-shaped parse starts from the one shared instruction (ADR-0047).
    assert TASK_PARSE_INSTRUCTION.startswith(PARSE_INSTRUCTION)
    for token in (
        "repeat",
        "daily",
        "weekly",
        "monthly",
        "weekdays",
        "month_day",
        "times a week",
        "quota",
        "target_count",
    ):
        assert token in TASK_PARSE_INSTRUCTION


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
        "cadence": None,
        "period": None,
        "target_count": None,
        "freq": "daily",
        "interval": 1,
        "weekdays": None,
        "month_day": None,
        "until": None,
        "count": None,
    }


# --- the tool-shaped path, not only its post-pass (ADR-0047) ----------------


def _no_tool_response(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=None))]
    )


async def test_parse_falls_back_to_structured_output_when_no_tool_is_called():
    parsed = _base_parsed(title="Call amma")
    responses = [
        _no_tool_response(None),
        _no_tool_response(json.dumps(parsed)),
    ]

    with patch("app.ai.llm.acompletion", side_effect=responses) as completion:
        from app.ai.llm import LiteLLMClient

        parser = TaskParser(LiteLLMClient(model="test", api_key="test"))
        result = await parser.parse("call amma tomorrow", goals=[])

    assert result.title == "Call amma"
    assert result.estimated_minutes == 30
    assert completion.await_count == 2
    # The fallback asks for JSON, not another tool call.
    assert "do not call a tool" in completion.await_args_list[1].kwargs["messages"][0]["content"]


async def test_parse_repairs_one_invalid_tool_call_then_succeeds():
    good = _base_parsed(title="Call amma")
    responses = [
        _tool_call_response({"priority": 3}),  # title missing → invalid
        _tool_call_response(good),
    ]

    with patch("app.ai.llm.acompletion", side_effect=responses) as completion:
        from app.ai.llm import LiteLLMClient

        parser = TaskParser(LiteLLMClient(model="test", api_key="test"))
        result = await parser.parse("call amma", goals=[])

    assert result.title == "Call amma"
    assert completion.await_count == 2
    repair_prompt = completion.await_args_list[1].kwargs["messages"][-1]["content"]
    assert "Validation error" in repair_prompt
    assert "correct the tool arguments" in repair_prompt


async def test_parse_happy_path_is_one_model_call():
    with patch(
        "app.ai.llm.acompletion", return_value=_tool_call_response(_base_parsed())
    ) as completion:
        from app.ai.llm import LiteLLMClient

        parser = TaskParser(LiteLLMClient(model="test", api_key="test"))
        result = await parser.parse("work out", goals=[])

    assert result.title == "Work out"
    assert completion.await_count == 1
    sent = completion.await_args.kwargs
    assert sent["tool_choice"] == "auto"
    assert sent["tools"][0]["function"]["name"] == "tasks__create"
