"""The phone's generic View Component summary card."""

import json

import pytest

from app.ai.assistant import get_assistant_llm
from app.ai.capabilities.views import VIEW_COMPONENTS
from app.ai.view_summaries import _BUILDERS, summarize_view
from app.core.auth.service import create_token
from app.domains.conversation.service import append_message, get_or_create_active


def _view(component_id: str, params: dict, title: str = "T") -> dict:
    return {"component_id": component_id, "title": title, "params": params}


def test_every_builder_is_a_registered_view_component():
    assert set(_BUILDERS) <= {spec.id for spec in VIEW_COMPONENTS}


def test_weight_trend_summary():
    points = [
        {"date": "2026-12-01", "weight_kg": 79.0, "ma7": None},
        {"date": "2026-12-06", "weight_kg": 79.0, "ma7": None},
        {"date": "2026-12-08", "weight_kg": 79.0, "ma7": None},
        {"date": "2026-12-13", "weight_kg": 78.4, "ma7": None},
    ]
    summary = summarize_view(_view("fitness.weight_trend", {"window": "30d", "points": points}))
    assert summary["figure"] == "78.4 kg"
    assert summary["line"] == "Down 0.6 kg this week"
    assert summary["sparkline"] == [79.0, 79.0, 79.0, 78.4]
    assert summary["actions"] == [
        {"label": "Log weight", "kind": "message", "target": "Log my weight: "},
        {"label": "Open on web", "kind": "open", "target": "/health"},
    ]


def test_nutrition_and_goals_and_trends():
    meals = [
        {"total_kcal": 600, "is_skipped": False},
        {"total_kcal": 640, "is_skipped": False},
        {"total_kcal": 900, "is_skipped": True},
    ]
    nutrition = summarize_view(_view("nutrition.log", {"date": "2026-12-13", "meals": meals}))
    assert nutrition["figure"] == "1,240 kcal"
    assert nutrition["line"] == "2 meals logged"

    goals = summarize_view(_view("goals.list", {"goals": [{"status": "active"}] * 3}))
    assert goals["figure"] == "3 goals"
    assert goals["actions"][-1] == {"label": "Open on web", "kind": "open", "target": "/goals"}

    trends = summarize_view(
        _view(
            "finance.trends",
            {
                "total": [{"month": "2026-11", "total_minor": 100000}],
                "by_head": [{"name": "Dining", "total_minor": 5000}],
                "current_month_total_minor": 1840000,
            },
        )
    )
    assert trends["figure"] == "₹18,400"
    assert trends["line"] == "Biggest: Dining"


def test_money_overview_and_review():
    overview = summarize_view(
        _view(
            "finance.overview",
            {
                "available_minor": 1840000,
                "window": {"start": "2026-12-01", "end": "2027-01-01"},
                "bills": [
                    {"name": "Rent", "due_on": "2026-12-28", "state": "due"},
                    {"name": "Old", "due_on": "2026-12-02", "state": "paid"},
                ],
            },
        )
    )
    assert overview["figure"] == "₹18,400"
    assert overview["line"] == "until 1 Jan · Rent due 28 Dec"
    assert overview["actions"] == [{"label": "Open on web", "kind": "open", "target": "/money"}]

    review = summarize_view(
        _view(
            "finance.review",
            {"transaction": {"amount_minor": 25000, "merchant": "Zomato"}, "question": None},
        )
    )
    assert review["figure"] == "₹250"
    assert review["line"] == "Needs a look: Zomato"


def test_garbage_and_empty_params_fall_back_to_default():
    for params in (
        {"points": "nope"},
        {"points": [{"weight_kg": 1, "date": "x"}, {"weight_kg": 2, "date": "y"}]},
        {},
    ):
        summary = summarize_view(_view("fitness.weight_trend", params, "Weight"))
        assert summary["title"] == "Weight"
        assert summary["figure"] is None
        assert summary["actions"][-1]["kind"] == "open"
    garbage = summarize_view({"component_id": "fitness.deficit", "title": "D", "params": {"x": 1}})
    assert garbage == {
        "title": "D",
        "figure": None,
        "line": None,
        "sparkline": None,
        "actions": [{"label": "Open on web", "kind": "open", "target": "/health"}],
    }
    assert summarize_view(None)["actions"] == [  # type: ignore[arg-type]
        {"label": "Open on web", "kind": "open", "target": "/"}
    ]
    unknown = summarize_view(_view("tasks.list", {"tasks": []}))
    assert unknown["actions"] == [{"label": "Open on web", "kind": "open", "target": "/tasks"}]


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


@pytest.mark.asyncio
async def test_get_conversation_carries_summary(client, db, sample_user):
    conversation = await get_or_create_active(db, sample_user.id)
    view = _view("goals.list", {"goals": [{"status": "active"}]}, "Goals")
    await append_message(db, conversation.id, "assistant", "here", view_references=[view])
    await db.commit()

    body = (await client.get("/api/conversation", headers=_headers(sample_user.id))).json()
    ref = body["messages"][0]["view_references"][0]
    assert ref["summary"]["figure"] == "1 goal"
    assert ref["summary"]["actions"][-1]["target"] == "/goals"


@pytest.mark.asyncio
async def test_sse_view_event_carries_summary(client, db, sample_user):
    from app.main import app
    from tests.test_conversation import ToolCallingLLM

    app.dependency_overrides[get_assistant_llm] = lambda: ToolCallingLLM(
        "tasks__list", {"status": "open"}
    )
    response = await client.post(
        "/api/conversation/turn", headers=_headers(sample_user.id), json={"message": "tasks"}
    )
    data = next(
        line[6:]
        for block in response.text.split("\n\n")
        if block.startswith("event: view")
        for line in block.splitlines()
        if line.startswith("data: ")
    )
    assert json.loads(data)["view"]["summary"]["actions"][-1]["kind"] == "open"


_ISO = __import__("re").compile(r"\d{4}-\d{2}-\d{2}")


def test_day_calendar_names_the_day_for_people():
    summary = summarize_view(_view("planner.dayCalendar", {"date": "2026-12-13"}, "Your day"))
    assert summary["title"] == "Your day"
    assert summary["figure"] == "Sun 13 Dec"
    assert not _ISO.search(summary["line"] or "")
    assert summary["actions"] == [{"label": "Open on web", "kind": "open", "target": "/planner"}]


def test_plan_vs_actual_reads_as_progress_not_a_date():
    params = {
        "date": "2026-12-13",
        "planned_items": 4,
        "done_items": 3,
        "planned_minutes": 150,
    }
    summary = summarize_view(_view("coaching.planVsActual", params, "Plan vs actual"))
    assert summary["figure"] == "3/4 done"
    assert summary["line"] == "Sun 13 Dec · 3 of 4 done · 2 h 30 min planned"
    old = summarize_view(_view("coaching.planVsActual", {"date": "2026-12-13"}, "Plan vs actual"))
    assert old["figure"] == "Sun 13 Dec"
    assert old["line"] is None


def test_no_summary_shows_a_raw_iso_value():
    cases = {
        "planner.dayCalendar": {"date": "2026-12-13"},
        "coaching.planVsActual": {"date": "2026-12-13", "planned_items": 0, "done_items": 0},
        "nutrition.log": {"date": "2026-12-13", "meals": []},
        "finance.overview": {
            "available_minor": 100,
            "window": {"start": "2026-12-01", "end": "2027-01-01"},
            "bills": [{"name": "Rent", "due_on": "2026-12-28"}],
        },
    }
    for component_id, params in cases.items():
        summary = summarize_view(_view(component_id, params, "T"))
        for value in (summary["figure"], summary["line"]):
            assert not _ISO.search(value or ""), (component_id, value)


@pytest.mark.parametrize(
    ("component_id", "params", "figure"),
    [
        ("fitness.weight_trend", {"window": "30d", "points": []}, "No weight logged"),
        ("nutrition.log", {"meals": []}, "No meals logged"),
        ("sleep.summary", {"logs": []}, "No sleep logged"),
        ("goals.list", {"goals": []}, "No goals yet"),
        ("memory.list", {"total": 0}, "Nothing remembered yet"),
        ("notes.list", {"notes": []}, "No notes yet"),
        (
            "finance.trends",
            {"current_month_total_minor": 0, "total": [], "by_head": []},
            "No spending yet",
        ),
    ],
)
def test_empty_states_read_as_people_text(component_id, params, figure):
    summary = summarize_view(_view(component_id, params))
    assert summary["figure"] == figure
    assert summary["line"]
    assert not summary["figure"][0].isdigit()  # never a bare zero


def test_sleep_empty_state_keeps_its_actions():
    summary = summarize_view(_view("sleep.summary", {"logs": []}))
    assert summary["line"] == "Nothing logged in the last 7 nights"
    assert [a["label"] for a in summary["actions"]] == ["Log sleep", "Open on web"]


def test_session_resolution_empty_tasks():
    summary = summarize_view(_view("planner.sessionResolution", {"block": {"title": "Focus"}}))
    assert summary["line"] == "No tasks in this session"
