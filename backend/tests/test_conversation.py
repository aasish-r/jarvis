import pytest

from app.ai.assistant import get_assistant_llm, run_turn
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

    async def stream_chat(self, messages, system_prompt=None):
        self.calls.append({"messages": messages, "system_prompt": system_prompt})
        for chunk in self.chunks:
            yield chunk


class BoomLLM:
    async def stream_chat(self, messages, system_prompt=None):
        raise RuntimeError("model exploded")
        yield ""  # pragma: no cover - makes this an async generator


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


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
async def test_turn_route_requires_auth(client):
    response = await client.post("/api/conversation/turn", json={"message": "hello"})
    assert response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_conversation_routes_require_auth(client):
    assert (await client.get("/api/conversation")).status_code in (401, 403)
    assert (await client.post("/api/conversation/clear")).status_code in (401, 403)
