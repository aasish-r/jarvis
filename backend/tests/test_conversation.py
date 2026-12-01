from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai.assistant import get_assistant_llm, run_turn, stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.domains.conversation.service import (
    clear_conversation,
    get_or_create_active,
    list_messages,
)


class FakeLLM:
    def __init__(self, chunks: list[str]):
        self.chunks = chunks
        self.calls: list[dict] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append({"messages": messages, "system_prompt": system_prompt, "tools": tools})
        for chunk in self.chunks:
            yield ChatChunk(text=chunk)


class ToolCallingLLM:
    """Scripted model: first turn calls a Capability, second turn answers in prose."""

    def __init__(self, tool_name: str, arguments: dict):
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls += 1
        if self.calls == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="You have open work waiting.")


class BoomLLM:
    async def stream_chat(self, messages, system_prompt=None, tools=None):
        raise RuntimeError("model exploded")
        yield ChatChunk()  # pragma: no cover - makes this an async generator


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _pair_device(client, user_id: str) -> tuple[str, str]:
    """Return (raw_device_token, device_id) for an already-created user."""
    headers = _headers(user_id)
    code = (await client.post("/api/wellbeing/link", headers=headers)).json()["code"]
    exch = (
        await client.post("/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"})
    ).json()
    return exch["token"], exch["device_id"]


def _device_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_turn_persists_user_and_assistant_messages(db, sample_user):
    llm = FakeLLM(["Hello", " there"])

    await run_turn(db, sample_user.id, "hi jarvis", llm)

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "hi jarvis"),
        ("assistant", "Hello there"),
    ]


@pytest.mark.asyncio
async def test_turn_sends_conversation_history_to_the_model(db, sample_user):
    llm = FakeLLM(["one"])
    await run_turn(db, sample_user.id, "first", llm)
    await run_turn(db, sample_user.id, "second", llm)

    second_call = llm.calls[-1]
    roles = [m["role"] for m in second_call["messages"]]
    assert roles == ["user", "assistant", "user"]


@pytest.mark.asyncio
async def test_turn_executes_a_capability_surfaces_view_and_persists(db, sample_user):
    from app.domains.tasks.models import Task

    db.add(Task(user_id=sample_user.id, title="Ship ticket 24", status="confirmed"))
    await db.flush()
    llm = ToolCallingLLM("tasks__list", {"status": "open"})

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show my tasks", llm, build_default_registry()
        )
    ]

    view_events = [e for e in events if e.type == "view"]
    assert len(view_events) == 1
    view = view_events[0].view
    assert view.component_id == "tasks.list"
    assert [t["title"] for t in view.params["tasks"]] == ["Ship ticket 24"]

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assistant = messages[-1]
    assert assistant.role == "assistant"
    assert assistant.content == "You have open work waiting."
    assert assistant.view_references == [view.to_dict()]


@pytest.mark.asyncio
async def test_turn_ignores_a_duplicate_view_reference_in_one_answer(db, sample_user):
    from app.domains.tasks.models import Task

    db.add(Task(user_id=sample_user.id, title="Ship ticket 24", status="confirmed"))
    await db.flush()

    class TwoCallLLM:
        def __init__(self):
            self.calls = 0

        async def stream_chat(self, messages, system_prompt=None, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield ChatChunk(
                    tool_call=ToolCall(
                        id="call_1", name="tasks__list", arguments={"status": "open"}
                    )
                )
                yield ChatChunk(
                    tool_call=ToolCall(
                        id="call_2",
                        name="view__show",
                        arguments={
                            "component_id": "tasks.list",
                            "title": "Open work",
                            # A valid payload: render() validates declared
                            # params schemas, so an empty payload would be a
                            # tool error and never reach the dedupe path.
                            "params": {"tasks": [{"id": "task-1", "title": "Ship ticket 24"}]},
                        },
                    )
                )
            else:
                yield ChatChunk(text="Here is your list, twice over.")

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show my tasks", TwoCallLLM(), build_default_registry()
        )
    ]

    assert [e.view.component_id for e in events if e.type == "view"] == ["tasks.list"]

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [v["title"] for v in messages[-1].view_references] == ["Task list"]


class ScriptedLLM:
    """Scripted model: one tool call per step, in order, then a prose answer."""

    def __init__(self, calls: list[tuple[str, dict]], answer: str = "Done."):
        self.script = calls
        self.answer = answer
        self.steps = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.steps += 1
        if self.steps <= len(self.script):
            name, arguments = self.script[self.steps - 1]
            yield ChatChunk(
                tool_call=ToolCall(id=f"call_{self.steps}", name=name, arguments=arguments)
            )
        else:
            yield ChatChunk(text=self.answer)


async def _turn_views(db, user_id: str, message: str, llm) -> tuple[list[str], list[str]]:
    """(streamed view ids, persisted view ids) for one turn."""
    events = [
        event async for event in stream_turn(db, user_id, message, llm, build_default_registry())
    ]
    conversation = await get_or_create_active(db, user_id)
    messages = await list_messages(db, conversation.id)
    return (
        [e.view.component_id for e in events if e.type == "view"],
        [v["component_id"] for v in messages[-1].view_references],
    )


@pytest.mark.asyncio
async def test_a_lookup_made_on_the_way_to_a_write_stays_out_of_the_panel(db, sample_user):
    # "Link it to the goal Jarvis": the model lists goals only to find the id,
    # then writes. The Panel Set shows what changed, not the lookup.
    llm = ScriptedLLM([("goals__list", {}), ("fitness__log_weight", {"weight_kg": 80.0})])

    streamed, persisted = await _turn_views(db, sample_user.id, "log 80kg", llm)

    assert streamed == ["fitness.weight_trend"]
    assert persisted == ["fitness.weight_trend"]


@pytest.mark.asyncio
async def test_a_lookup_after_a_write_stays_out_of_the_panel(db, sample_user):
    llm = ScriptedLLM([("fitness__log_weight", {"weight_kg": 80.0}), ("goals__list", {})])

    streamed, persisted = await _turn_views(db, sample_user.id, "log 80kg", llm)

    assert streamed == ["fitness.weight_trend"]
    assert persisted == ["fitness.weight_trend"]


@pytest.mark.asyncio
async def test_a_read_only_turn_still_shows_what_it_read(db, sample_user):
    llm = ScriptedLLM([("goals__list", {})])

    streamed, persisted = await _turn_views(db, sample_user.id, "show my goals", llm)

    assert streamed == ["goals.list"]
    assert persisted == ["goals.list"]


@pytest.mark.asyncio
async def test_turn_handles_a_multi_step_task_request_and_names_the_task(db, sample_user):
    from datetime import timedelta

    from app.core.time import today as today_helper
    from app.domains.tasks.models import Task

    today = await today_helper(db, sample_user.id)
    dry_cleaning = Task(
        user_id=sample_user.id,
        title="Pick up dry cleaning",
        status="scheduled",
        scheduled_date=today,
    )
    other = Task(user_id=sample_user.id, title="Call the plumber", status="scheduled")
    db.add_all([dry_cleaning, other])
    await db.flush()

    class MultiStepLLM:
        """Scripted model: list open work, defer the matching task, then answer."""

        def __init__(self):
            self.calls = 0

        async def stream_chat(self, messages, system_prompt=None, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield ChatChunk(
                    tool_call=ToolCall(
                        id="call_1", name="tasks__list", arguments={"status": "open"}
                    )
                )
            elif self.calls == 2:
                yield ChatChunk(
                    tool_call=ToolCall(
                        id="call_2",
                        name="tasks__defer",
                        arguments={
                            "task_id": dry_cleaning.id,
                            "new_date": (today + timedelta(days=1)).isoformat(),
                            "reason": "busy today",
                        },
                    )
                )
            else:
                yield ChatChunk(
                    text="Deferred 'Pick up dry cleaning' to tomorrow since you're busy today."
                )

    events = [
        event
        async for event in stream_turn(
            db,
            sample_user.id,
            "defer the dry cleaning one",
            MultiStepLLM(),
            build_default_registry(),
        )
    ]

    await db.refresh(dry_cleaning)
    assert dry_cleaning.scheduled_date == today + timedelta(days=1)
    assert dry_cleaning.deferred_count == 1
    # The other task is untouched.
    assert (await db.get(Task, other.id)).scheduled_date is None

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assistant = messages[-1]
    assert assistant.role == "assistant"
    assert "Pick up dry cleaning" in assistant.content
    # The list was only a lookup on the way to the write, so its (pre-defer)
    # snapshot stays out of the Panel Set; the defer renders no view itself.
    assert assistant.view_references == []
    assert events[-1].type == "done"


@pytest.mark.asyncio
async def test_turn_resolves_a_health_statement_and_logs_it(db, sample_user):
    from app.domains.nutrition.models import NutritionLog

    llm = ToolCallingLLM(
        "nutrition__log_meal",
        {"description": "Chicken salad", "meal_type": "lunch", "total_kcal": 450},
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "I had a chicken salad for lunch", llm, build_default_registry()
        )
    ]

    logs = (
        (await db.execute(select(NutritionLog).where(NutritionLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert [log.description for log in logs] == ["Chicken salad"]

    view_events = [e for e in events if e.type == "view"]
    assert [e.view.component_id for e in view_events] == ["nutrition.log"]
    assert view_events[0].view.params["meals"][0]["total_kcal"] == 450

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert messages[-1].role == "assistant"
    assert messages[-1].view_references == [view_events[0].view.to_dict()]


@pytest.mark.asyncio
async def test_turn_renders_a_health_view_from_real_data(db, sample_user):
    from app.domains.fitness.weight_models import WeightLog

    db.add(
        WeightLog(
            user_id=sample_user.id,
            date=date.today(),
            weight_kg=81.0,
            status="confirmed",
        )
    )
    await db.flush()

    llm = ToolCallingLLM("fitness__weight_trend", {})

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show my weight trend", llm, build_default_registry()
        )
    ]

    view_events = [e for e in events if e.type == "view"]
    assert [e.view.component_id for e in view_events] == ["fitness.weight_trend"]
    assert view_events[0].view.params["points"][0]["weight_kg"] == 81.0


@pytest.mark.asyncio
async def test_turn_logs_a_weight_and_surfaces_the_trend(db, sample_user):
    from app.domains.fitness.weight_models import WeightLog

    llm = ToolCallingLLM("fitness__log_weight", {"weight_kg": 92.4})

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "Log today's weight as 92.4kg", llm, build_default_registry()
        )
    ]

    logs = (
        (await db.execute(select(WeightLog).where(WeightLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert [log.weight_kg for log in logs] == [92.4]

    view_events = [e for e in events if e.type == "view"]
    assert [e.view.component_id for e in view_events] == ["fitness.weight_trend"]
    assert view_events[0].view.params["points"][0]["weight_kg"] == 92.4


@pytest.mark.asyncio
async def test_turn_persists_empty_view_references_when_no_capability_runs(db, sample_user):
    llm = FakeLLM(["Just prose"])
    await run_turn(db, sample_user.id, "hello", llm)

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert messages[-1].view_references == []


@pytest.mark.asyncio
async def test_clear_archives_active_conversation_and_starts_fresh(db, sample_user):
    llm = FakeLLM(["ok"])
    await run_turn(db, sample_user.id, "one", llm)
    old = await get_or_create_active(db, sample_user.id)

    new = await clear_conversation(db, sample_user.id)

    assert new.id != old.id
    assert new.status == "active"
    assert old.status == "archived"
    assert await list_messages(db, new.id) == []
    assert (await get_or_create_active(db, sample_user.id)).id == new.id


def _race_a_concurrent_clear(db, monkeypatch, user_id: str) -> dict[str, str]:
    """Make the user's next ``clear_conversation`` lose the fresh-row insert race.

    The test session runs on a single connection (``StaticPool``), so two real
    sessions cannot interleave. Instead the next archive flush commits, then a
    rival clear installs its fresh active Conversation — exactly where a queued
    duplicate request lands: after this request's archive, before its own insert.
    Returns a holder whose ``"id"`` is the rival's Conversation id.
    """
    from app.domains.conversation.models import Conversation

    original_flush = db.flush
    winner: dict[str, str] = {}

    async def flush_with_a_racing_clear(*args, **kwargs):
        result = await original_flush(*args, **kwargs)
        if not winner:
            # This request's archive is flushed; commit it, then let the rival's
            # fresh active row land before our own insert.
            await db.commit()
            rival = Conversation(user_id=user_id, status="active")
            db.add(rival)
            await original_flush()
            await db.commit()
            winner["id"] = rival.id
        return result

    monkeypatch.setattr(db, "flush", flush_with_a_racing_clear)
    return winner


@pytest.mark.asyncio
async def test_clear_conversation_survives_a_concurrent_clear_winning_the_insert_race(
    db, sample_user, monkeypatch
):
    """A clear that loses the insert race returns the winner's fresh Conversation.

    Two duplicate clears queued behind a stalled server both archive, then both
    insert a fresh active row; the partial unique index rejects the loser's
    insert. The loser must roll back and hand back the winner's row instead of
    raising the production 2026-10-27 IntegrityError.
    """
    from app.domains.conversation.models import Conversation

    await run_turn(db, sample_user.id, "one", FakeLLM(["ok"]))
    old = await get_or_create_active(db, sample_user.id)
    # Capture the id up front: the lost race rolls the session back, which expires
    # every loaded instance (reading `sample_user.id` afterwards would reload it).
    user_id = sample_user.id
    winner = _race_a_concurrent_clear(db, monkeypatch, user_id)

    fresh = await clear_conversation(db, user_id)

    await db.refresh(old)
    await db.refresh(fresh)
    assert fresh.status == "active"
    assert fresh.id == winner["id"]
    assert fresh.id != old.id
    assert old.status == "archived"
    # The rollback left a working session: the winner's row is still the active one.
    assert (await get_or_create_active(db, user_id)).id == fresh.id

    rows = (
        (await db.execute(select(Conversation).where(Conversation.user_id == user_id)))
        .scalars()
        .all()
    )
    assert [row.id for row in rows if row.status == "active"] == [fresh.id]


@pytest.mark.asyncio
async def test_clear_route_returns_200_when_a_concurrent_clear_wins_the_insert_race(
    client, db, sample_user, monkeypatch
):
    """The production 500: the losing duplicate clear must still answer 200."""
    from app.domains.conversation.models import Conversation

    await run_turn(db, sample_user.id, "one", FakeLLM(["ok"]))
    user_id = sample_user.id
    winner = _race_a_concurrent_clear(db, monkeypatch, user_id)

    response = await client.post("/api/conversation/clear", headers=_headers(user_id))

    assert response.status_code == 200
    assert response.json()["id"] == winner["id"]
    assert response.json()["messages"] == []
    rows = (
        (await db.execute(select(Conversation).where(Conversation.user_id == user_id)))
        .scalars()
        .all()
    )
    assert [row.id for row in rows if row.status == "active"] == [winner["id"]]


@pytest.mark.asyncio
async def test_turn_route_streams_events_and_persists(client, db, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM(["Hi", "!"])

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "hello"},
    )

    assert response.status_code == 200
    assert "event: thinking" in response.text
    assert "event: token" in response.text
    assert "event: done" in response.text

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "hello"),
        ("assistant", "Hi!"),
    ]


@pytest.mark.asyncio
async def test_turn_route_streams_view_event_for_a_capability(client, db, sample_user):
    from app.domains.tasks.models import Task

    db.add(Task(user_id=sample_user.id, title="Route task", status="confirmed"))
    await db.flush()
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: ToolCallingLLM(
        "tasks__list", {"status": "open"}
    )

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "show my tasks"},
    )

    assert response.status_code == 200
    assert "event: view" in response.text
    assert "tasks.list" in response.text


@pytest.mark.asyncio
async def test_turn_route_streams_data_changed_effects(client, db, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: ToolCallingLLM(
        "planner__create_slot",
        {
            "block_type": "focus",
            "starts_at": "2026-09-16T09:00:00",
            "ends_at": "2026-09-16T10:00:00",
        },
    )

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "schedule a focus block at 9"},
    )

    assert response.status_code == 200
    assert "event: data_changed" in response.text
    assert "dayPlan:2026-09-16" in response.text


@pytest.mark.asyncio
async def test_turn_route_reports_model_failure_as_error_event(client, db, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: BoomLLM()

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "hello"},
    )

    assert response.status_code == 200
    assert "event: error" in response.text

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [m.role for m in messages] == ["user"]


@pytest.mark.asyncio
async def test_conversation_route_returns_active_conversation_history(client, db, sample_user):
    llm = FakeLLM(["hi back"])
    await run_turn(db, sample_user.id, "hello", llm)

    response = await client.get(
        "/api/conversation",
        headers=_headers(sample_user.id),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "active"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]


@pytest.mark.asyncio
async def test_get_conversation_does_not_create_one_for_a_new_user(client, db, sample_user):
    from sqlalchemy import select

    from app.domains.conversation.models import Conversation

    response = await client.get("/api/conversation", headers=_headers(sample_user.id))

    assert response.status_code == 200
    assert response.json()["messages"] == []
    rows = (
        (await db.execute(select(Conversation).where(Conversation.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert rows == []


@pytest.mark.asyncio
async def test_turn_route_requires_auth(client):
    response = await client.post("/api/conversation/turn", json={"message": "hello"})
    assert response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_conversation_routes_require_auth(client):
    assert (await client.get("/api/conversation")).status_code in (401, 403)
    assert (await client.post("/api/conversation/clear")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_turn_bulk_completes_every_matching_task_and_records_a_batch_undo(db, sample_user):
    from app.domains.tasks.models import Task

    a = Task(user_id=sample_user.id, title="A", status="confirmed")
    b = Task(user_id=sample_user.id, title="B", status="confirmed")
    c = Task(user_id=sample_user.id, title="Already done", status="done")
    db.add_all([a, b, c])
    await db.flush()

    llm = ToolCallingLLM("tasks__bulk_complete", {"status": "open"})

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "mark everything done", llm, build_default_registry()
        )
    ]

    await db.refresh(a)
    await db.refresh(b)
    await db.refresh(c)
    assert a.status == "done"
    assert b.status == "done"
    assert c.status == "done"
    assert events[-1].type == "done"

    from sqlalchemy import select

    from app.domains.assistant_actions.models import AssistantAction

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "tasks.bulk_complete"
    assert action.undo_capability_name == "tasks.restore_batch"
    assert len(action.undo_params["tasks"]) == 2


# ---------------------------------------------------------------------------
# Device-token auth on the Conversation API (ADR-0029)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_route_accepts_device_token(client, db, sample_user):
    from app.main import app

    token, _device_id = await _pair_device(client, sample_user.id)
    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM(["Hi", "!"])

    response = await client.post(
        "/api/conversation/turn",
        headers=_device_headers(token),
        json={"message": "hello"},
    )

    assert response.status_code == 200
    assert "event: thinking" in response.text
    assert "event: token" in response.text
    assert "event: done" in response.text

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "hello"),
        ("assistant", "Hi!"),
    ]


@pytest.mark.asyncio
async def test_turn_route_device_token_runs_capabilities(client, db, sample_user):
    from app.domains.tasks.models import Task
    from app.main import app

    token, _device_id = await _pair_device(client, sample_user.id)
    db.add(Task(user_id=sample_user.id, title="Device task", status="confirmed"))
    await db.flush()
    app.dependency_overrides[get_assistant_llm] = lambda: ToolCallingLLM(
        "tasks__list", {"status": "open"}
    )

    response = await client.post(
        "/api/conversation/turn",
        headers=_device_headers(token),
        json={"message": "show my tasks"},
    )

    assert response.status_code == 200
    assert "event: view" in response.text
    assert "tasks.list" in response.text


@pytest.mark.asyncio
async def test_turn_route_device_token_revoked_is_401(client, sample_user):
    token, device_id = await _pair_device(client, sample_user.id)

    revoke = await client.delete(
        f"/api/wellbeing/devices/{device_id}", headers=_headers(sample_user.id)
    )
    assert revoke.status_code == 204

    response = await client.post(
        "/api/conversation/turn",
        headers=_device_headers(token),
        json={"message": "hello"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_turn_route_invalid_device_secret_is_401(client, sample_user):
    _token, device_id = await _pair_device(client, sample_user.id)

    response = await client.post(
        "/api/conversation/turn",
        headers=_device_headers(f"{device_id}.wrong"),
        json={"message": "hello"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
@pytest.mark.parametrize("credential", ["not-a-token", "a.b", "a.", ".b", "not.a.jwt"])
async def test_turn_route_malformed_credential_is_401(client, credential):
    response = await client.post(
        "/api/conversation/turn",
        headers=_device_headers(credential),
        json={"message": "hello"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


@pytest.mark.asyncio
async def test_turn_route_valid_jwt_error_is_not_masked_by_device_fallback(client, db, sample_user):
    token = create_token(sample_user.id)
    sample_user.password_changed_at = datetime.now(UTC) + timedelta(seconds=60)
    await db.flush()

    response = await client.post(
        "/api/conversation/turn",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "hello"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Password changed, please log in again"


@pytest.mark.asyncio
async def test_turn_route_absent_credential_shape_unchanged(client):
    response = await client.post("/api/conversation/turn", json={"message": "hello"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.asyncio
async def test_conversation_routes_accept_device_token(client, sample_user):
    token, _device_id = await _pair_device(client, sample_user.id)
    headers = _device_headers(token)

    assert (await client.get("/api/conversation", headers=headers)).status_code == 200
    assert (await client.post("/api/conversation/clear", headers=headers)).status_code == 200

    # The action routes resolve the same User: a missing id reaches the handler
    # (404) rather than being rejected as unauthenticated.
    approve = await client.post(
        "/api/conversation/pending-actions/missing/approve", headers=headers
    )
    assert approve.status_code == 404
    reject = await client.post("/api/conversation/pending-actions/missing/reject", headers=headers)
    assert reject.status_code == 404
    undo = await client.post("/api/conversation/actions/missing/undo", headers=headers)
    assert undo.status_code == 404

    invoke = await client.post(
        "/api/conversation/actions/invoke",
        headers=headers,
        json={"component_id": "missing.component", "action_id": "x"},
    )
    assert invoke.status_code == 404

    session = await client.post(
        "/api/conversation/session-resolution",
        headers=headers,
        json={"slot_id": "missing"},
    )
    assert session.status_code == 404


# ---------------------------------------------------------------------------
# Pending-suggestion read + resolution over the device token (#142)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_conversation_returns_pending_suggestions(client, db, sample_user):
    from app.domains.goals.models import Goal
    from app.domains.suggestions.models import Suggestion

    goal = Goal(user_id=sample_user.id, name="Ship Jarvis MVP", category="work", status="active")
    db.add(goal)
    await db.flush()
    pending = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Call amma at 9 pm",
        parsed_data={"priority": 5},
        goal_id=goal.id,
    )
    resolved = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Already handled",
        status="dismissed",
    )
    db.add_all([pending, resolved])
    await db.flush()

    response = await client.get("/api/conversation", headers=_headers(sample_user.id))

    assert response.status_code == 200
    rows = response.json()["pending_suggestions"]
    assert [row["id"] for row in rows] == [pending.id]
    row = rows[0]
    assert row["type"] == "task"
    assert row["body_text"] == "Call amma at 9 pm"
    assert row["parsed_data"]["priority"] == 5
    assert row["goal_id"] == goal.id
    assert row["goal_name"] == "Ship Jarvis MVP"
    assert row["created_at"]


@pytest.mark.asyncio
async def test_get_conversation_pending_suggestions_via_device_token(client, db, sample_user):
    from app.domains.suggestions.models import Suggestion

    token, _device_id = await _pair_device(client, sample_user.id)
    db.add(
        Suggestion(
            user_id=sample_user.id,
            type="goal_nudge",
            body_text="Want to activate 'Read more'?",
            parsed_data={"action": "activate"},
        )
    )
    await db.flush()

    response = await client.get("/api/conversation", headers=_device_headers(token))

    assert response.status_code == 200
    rows = response.json()["pending_suggestions"]
    assert [row["type"] for row in rows] == ["goal_nudge"]


@pytest.mark.asyncio
async def test_pending_suggestions_are_scoped_to_the_device_user(client, db, sample_user):
    from app.core.models import User
    from app.domains.suggestions.models import Suggestion

    other = User(email="other@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    db.add(Suggestion(user_id=other.id, type="task", body_text="Not mine", parsed_data={}))
    await db.flush()

    token, _device_id = await _pair_device(client, sample_user.id)
    response = await client.get("/api/conversation", headers=_device_headers(token))

    assert response.status_code == 200
    assert response.json()["pending_suggestions"] == []


@pytest.mark.asyncio
async def test_device_token_can_approve_a_pending_suggestion(client, db, sample_user):
    from app.domains.suggestions.models import Suggestion

    token, _device_id = await _pair_device(client, sample_user.id)
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="tomorrow_candidate",
        body_text="Prepare demo notes tomorrow",
        parsed_data={"prefer_tomorrow": True},
    )
    db.add(suggestion)
    await db.flush()

    response = await client.post(
        f"/api/conversation/pending-actions/{suggestion.id}/approve",
        headers=_device_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    await db.refresh(suggestion)
    assert suggestion.status == "approved"


@pytest.mark.asyncio
async def test_device_token_can_reject_a_pending_suggestion(client, db, sample_user):
    from app.domains.suggestions.models import Suggestion

    token, _device_id = await _pair_device(client, sample_user.id)
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Dismiss me",
        parsed_data={},
    )
    db.add(suggestion)
    await db.flush()

    response = await client.post(
        f"/api/conversation/pending-actions/{suggestion.id}/reject",
        headers=_device_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    await db.refresh(suggestion)
    assert suggestion.status == "dismissed"
    assert suggestion.resolved_at is not None


@pytest.mark.asyncio
async def test_resolving_an_already_resolved_suggestion_is_409(client, db, sample_user):
    from app.domains.suggestions.models import Suggestion

    token, _device_id = await _pair_device(client, sample_user.id)
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="Done already",
        parsed_data={},
        status="approved",
    )
    db.add(suggestion)
    await db.flush()

    response = await client.post(
        f"/api/conversation/pending-actions/{suggestion.id}/approve",
        headers=_device_headers(token),
    )

    assert response.status_code == 409
    assert response.json()["error"] == "already_resolved"


@pytest.mark.asyncio
async def test_resolving_another_users_suggestion_is_404(client, db, sample_user):
    from app.core.models import User
    from app.domains.suggestions.models import Suggestion

    other = User(email="other2@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    suggestion = Suggestion(
        user_id=other.id,
        type="task",
        body_text="Not mine",
        parsed_data={},
    )
    db.add(suggestion)
    await db.flush()

    token, _device_id = await _pair_device(client, sample_user.id)
    response = await client.post(
        f"/api/conversation/pending-actions/{suggestion.id}/reject",
        headers=_device_headers(token),
    )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Image attachments on a turn (#147)
# ---------------------------------------------------------------------------

# A 1x1 transparent PNG, base64 (no data-URL prefix) — small, valid image bytes.
_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


@pytest.mark.asyncio
async def test_turn_persists_an_attachment_on_the_user_message(db, sample_user):
    llm = FakeLLM(["Nice photo!"])

    await run_turn(
        db,
        sample_user.id,
        "what is this?",
        llm,
        attachment={"media_type": "image/png", "data": _PNG_B64},
    )

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[0].attachments == [{"media_type": "image/png", "data": _PNG_B64}]
    # The assistant reply carries no attachment.
    assert messages[1].attachments == []


@pytest.mark.asyncio
async def test_turn_without_attachment_leaves_it_empty(db, sample_user):
    llm = FakeLLM(["hello"])

    await run_turn(db, sample_user.id, "just text", llm)

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert messages[0].attachments == []


@pytest.mark.asyncio
async def test_turn_sends_the_attachment_to_the_model_as_an_image_url(db, sample_user):
    llm = FakeLLM(["ok"])

    await run_turn(
        db,
        sample_user.id,
        "what is this?",
        llm,
        attachment={"media_type": "image/png", "data": _PNG_B64},
    )

    user_message = llm.calls[-1]["messages"][0]
    assert user_message["role"] == "user"
    content = user_message["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "what is this?"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == f"data:image/png;base64,{_PNG_B64}"


@pytest.mark.asyncio
async def test_text_only_turn_sends_plain_string_content_to_the_model(db, sample_user):
    llm = FakeLLM(["hi"])

    await run_turn(db, sample_user.id, "just text", llm)

    assert llm.calls[-1]["messages"][0] == {"role": "user", "content": "just text"}


@pytest.mark.asyncio
async def test_turn_route_accepts_an_attachment_and_returns_it_in_the_thread(
    client, db, sample_user
):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM(["I see a dot."])

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={
            "message": "what is this?",
            "attachment": {"media_type": "image/png", "data": _PNG_B64},
        },
    )
    assert response.status_code == 200
    assert "event: done" in response.text

    thread = await client.get("/api/conversation", headers=_headers(sample_user.id))
    assert thread.status_code == 200
    messages = thread.json()["messages"]
    assert messages[0]["role"] == "user"
    assert messages[0]["attachments"] == [{"media_type": "image/png", "data": _PNG_B64}]
    # A text-only message still renders `attachments` as an empty list, so the
    # client can rely on the field being present.
    assert messages[1]["attachments"] == []


@pytest.mark.asyncio
async def test_turn_route_text_only_body_is_unchanged(client, db, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM(["hi"])

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "hello"},
    )
    assert response.status_code == 200

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(m.role, m.content, m.attachments) for m in messages] == [
        ("user", "hello", []),
        ("assistant", "hi", []),
    ]


@pytest.mark.asyncio
async def test_attachment_is_scoped_to_the_sending_user(client, db, sample_user):
    from app.core.models import User
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM(["ok"])
    other = User(email="other3@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()

    await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={
            "message": "mine only",
            "attachment": {"media_type": "image/png", "data": _PNG_B64},
        },
    )

    # The other user's thread has no messages (and no attachment).
    other_thread = await client.get("/api/conversation", headers=_headers(other.id))
    assert other_thread.status_code == 200
    assert other_thread.json()["messages"] == []

    # The sender's conversation is the only one holding the attachment.
    from app.domains.conversation.models import Conversation

    other_conversations = (
        (await db.execute(select(Conversation).where(Conversation.user_id == other.id)))
        .scalars()
        .all()
    )
    assert other_conversations == []
