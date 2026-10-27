import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select

from app.ai.task_filter_parser import TaskFilterParser
from app.domains.audit.models import AiAuditLog


def _tool_call_response(arguments: dict | str) -> SimpleNamespace:
    """One non-streaming completion that requests the ``tasks.list`` tool."""
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=None,
                    tool_calls=[
                        SimpleNamespace(
                            id="call_1",
                            function=SimpleNamespace(name="tasks__list", arguments=raw),
                        )
                    ],
                )
            )
        ]
    )


async def _parse(draft: dict, *, text: str = "sentence", goals=None, today=None):
    with patch("app.ai.llm.acompletion", return_value=_tool_call_response(draft)):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        return await TaskFilterParser(llm).parse(text, goals=goals, today=today)


async def test_parse_maps_a_sentence_to_the_expected_filter():
    result = await _parse(
        {"priority": 1, "life_area": "work", "query": "retro"}, text="urgent work retro"
    )

    assert result.priority == 1
    assert result.life_area == "work"
    assert result.query == "retro"


async def test_parse_resolves_owned_goal_names_to_ids():
    goals = [{"id": "g1", "name": "Learn music", "life_area": "work"}]

    result = await _parse({"goal_name": "learn music"}, goals=goals)

    assert result.goal_id == "g1"


async def test_parse_drops_hallucinated_goal_ids():
    goals = [{"id": "g1", "name": "Learn music", "life_area": "work"}]

    result = await _parse({"goal_id": "ghost"}, goals=goals)

    assert result.goal_id is None


async def test_parse_resolves_relative_dates_against_the_user_clock():
    result = await _parse(
        {"due_after": "tomorrow", "due_before": "october"},
        today=date(2026, 9, 25),
    )

    assert result.due_after == date(2026, 9, 26)
    assert result.due_before == date(2026, 10, 1)


async def test_parse_bounds_this_week_to_the_current_week():
    today = date(2026, 9, 25)
    monday = today - timedelta(days=today.weekday())

    result = await _parse({"due_after": "this week"}, today=today)

    assert result.due_after == monday
    assert result.due_before == monday + timedelta(days=7)


async def test_parse_bounds_next_week_to_the_following_week():
    today = date(2026, 9, 25)
    monday = today - timedelta(days=today.weekday()) + timedelta(days=7)

    result = await _parse({"due_before": "next week"}, today=today)

    assert result.due_after == monday
    assert result.due_before == monday + timedelta(days=7)


async def test_parse_clamps_an_inverted_due_window():
    result = await _parse(
        {"due_after": "2026-10-10", "due_before": "2026-10-01"},
        today=date(2026, 9, 25),
    )

    assert result.due_after == date(2026, 10, 10)
    assert result.due_before is None


async def test_parse_scheduled_today_yields_a_full_scheduled_day_window():
    today = date(2026, 9, 25)

    result = await _parse(
        {"scheduled_after": "today", "scheduled_before": "today"},
        text="tasks scheduled for today",
        today=today,
    )

    assert result.scheduled_after == today
    assert result.scheduled_before == today + timedelta(days=1)
    assert result.due_after is None
    assert result.due_before is None


async def test_parse_due_today_widens_to_a_full_day_window():
    today = date(2026, 9, 25)

    result = await _parse(
        {"due_after": "today", "due_before": "today"},
        text="tasks due today",
        today=today,
    )

    assert result.due_after == today
    assert result.due_before == today + timedelta(days=1)


async def test_parse_scheduled_today_prefers_scheduled_over_a_due_window():
    today = date(2026, 9, 25)

    result = await _parse(
        {"due_after": "today", "due_before": "today"},
        text="what's scheduled today",
        today=today,
    )

    assert result.scheduled_after == today
    assert result.scheduled_before == today + timedelta(days=1)
    assert result.due_after is None
    assert result.due_before is None


async def test_parse_scheduled_this_week_bounds_the_scheduled_week():
    today = date(2026, 9, 25)
    monday = today - timedelta(days=today.weekday())

    result = await _parse(
        {"scheduled_before": "this week"},
        text="scheduled this week",
        today=today,
    )

    assert result.scheduled_after == monday
    assert result.scheduled_before == monday + timedelta(days=7)
    assert result.due_after is None
    assert result.due_before is None


async def test_parse_a_single_scheduled_bound_stays_a_bound():
    today = date(2026, 9, 25)

    result = await _parse(
        {"scheduled_after": "today"},
        text="scheduled from today",
        today=today,
    )

    assert result.scheduled_after == today
    assert result.scheduled_before is None


async def test_scheduling_word_without_a_date_does_not_invent_a_window():
    result = await _parse({}, text="unscheduled tasks")

    assert result.scheduled_after is None
    assert result.scheduled_before is None
    assert result.due_after is None
    assert result.due_before is None


async def test_parse_mixed_sentence_yields_text_and_due_filters():
    result = await _parse(
        {"query": "party", "due_before": "2026-10-01"},
        text="tasks about the party due before October",
    )

    assert result.query == "party"
    assert result.due_before == date(2026, 10, 1)


async def test_unparseable_text_falls_back_to_free_text_query():
    result = await _parse({}, text="hmm not sure what this means")

    assert result.query == "hmm not sure what this means"
    assert result.goal_id is None
    assert result.due_after is None
    assert result.due_before is None
    assert result.priority is None


async def test_filter_parse_endpoint_returns_filter_and_audits(client, db):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "filter@e.com", "password": "p", "name": "Filter"},
    )
    headers = {"Authorization": f"Bearer {registered.json()['token']}"}
    response = _tool_call_response({"query": "party", "due_before": "2026-10-01"})

    with patch("app.ai.llm.acompletion", return_value=response):
        res = await client.post(
            "/api/tasks/filter/parse",
            headers=headers,
            json={"text": "tasks about the party due before October"},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["query"] == "party"
    assert body["due_before"] == "2026-10-01"

    audits = (
        (await db.execute(select(AiAuditLog).where(AiAuditLog.action_type == "task_filter_parse")))
        .scalars()
        .all()
    )
    assert len(audits) == 1


async def test_filter_parse_endpoint_falls_back_to_query(client, db):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "filter2@e.com", "password": "p", "name": "Filter2"},
    )
    headers = {"Authorization": f"Bearer {registered.json()['token']}"}

    with patch("app.ai.llm.acompletion", return_value=_tool_call_response({})):
        res = await client.post(
            "/api/tasks/filter/parse",
            headers=headers,
            json={"text": "just some words"},
        )

    assert res.status_code == 200
    assert res.json()["query"] == "just some words"


async def test_parse_maps_recurring_on_and_off():
    """/filter/parse inherits the shared filter's recurring predicate (T2 #240)."""
    recurring = await _parse({"recurring": True}, text="show my repeating tasks")
    one_off = await _parse({"recurring": False}, text="show one-off tasks")

    assert recurring.recurring is True
    assert one_off.recurring is False


# --- tool-shaped parse specifics (ADR-0047) --------------------------------


async def test_parse_ignores_the_inherited_view_argument():
    """A parse never chooses a view: the filter has no view field at all."""
    result = await _parse({"view": "board", "query": "retro"}, text="retro tasks")

    assert result.query == "retro"
    assert not hasattr(result, "view")


async def test_parse_carries_an_inherited_created_window():
    """`created_after/before` are inherited from tasks.list and not dropped."""
    result = await _parse(
        {"created_after": "2026-09-01", "created_before": "2026-10-01"},
        text="tasks created last month",
    )

    assert result.created_after == date(2026, 9, 1)
    assert result.created_before == date(2026, 10, 1)


def test_filter_parse_instruction_is_the_shared_prefix_plus_filter_guidance():
    from app.ai.parse_tools import PARSE_INSTRUCTION
    from app.ai.task_filter_parser import FILTER_PARSE_INSTRUCTION

    assert FILTER_PARSE_INSTRUCTION.startswith(PARSE_INSTRUCTION)
    for token in ("goal_name", "due_after", "scheduled_after", "relative"):
        assert token in FILTER_PARSE_INSTRUCTION
