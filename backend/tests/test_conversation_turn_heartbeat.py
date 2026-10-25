import asyncio

import pytest

from app.ai.assistant import get_assistant_llm
from app.ai.llm import ChatChunk
from app.core.auth.service import create_token
from app.domains.conversation import router as conversation_router
from app.domains.conversation.service import get_or_create_active, list_messages


class SlowFirstChunkLLM:
    """A model whose first byte arrives after a stall longer than a heartbeat."""

    def __init__(self, delay: float, chunks: list[str]):
        self.delay = delay
        self.chunks = chunks

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        await asyncio.sleep(self.delay)
        for chunk in self.chunks:
            yield ChatChunk(text=chunk)


class FakeLLM:
    async def stream_chat(self, messages, system_prompt=None, tools=None):
        yield ChatChunk(text="Hi!")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


@pytest.mark.asyncio
async def test_turn_stream_sends_keep_alives_during_a_model_stall(
    client, db, sample_user, monkeypatch
):
    from app.main import app

    # The heartbeat interval is the thing under test; the model stall stays an
    # order of magnitude longer than one interval so the frame is deterministic.
    monkeypatch.setattr(conversation_router, "TURN_HEARTBEAT_SECONDS", 0.02)
    app.dependency_overrides[get_assistant_llm] = lambda: SlowFirstChunkLLM(
        delay=0.2, chunks=["Hi", "!"]
    )

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "hello"},
        timeout=10.0,
    )

    assert response.status_code == 200
    # The silent streak is filled with comment frames, not empty events.
    assert ": keep-alive\n\n" in response.text
    # Real event frames still arrive unchanged, and the heartbeats only fill the
    # stall: none before the model starts answering or after the stream ends.
    assert response.text.index(": keep-alive") < response.text.index("event: token")
    assert ": keep-alive" not in response.text[response.text.index("event: done") :]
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
async def test_turn_stream_sends_no_keep_alive_when_the_model_is_not_stalled(client, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: FakeLLM()

    response = await client.post(
        "/api/conversation/turn",
        headers=_headers(sample_user.id),
        json={"message": "hello"},
    )

    assert response.status_code == 200
    assert ": keep-alive" not in response.text
