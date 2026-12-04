"""A turn's model messages end with its own user message, even when another
turn on the same conversation saved its messages in between (#562)."""

import pytest

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk


class RecordingLLM:
    def __init__(self, reply: str):
        self.reply = reply
        self.calls: list[list[dict]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append([dict(m) for m in messages])
        yield ChatChunk(text=self.reply)


@pytest.mark.asyncio
async def test_interleaved_turn_history_ends_with_its_own_user_message(db, sample_user):
    llm_a, llm_b = RecordingLLM("reply A"), RecordingLLM("reply B")
    registry = build_default_registry()

    turn_a = stream_turn(db, sample_user.id, "message A", llm_a, registry)
    first = await turn_a.__anext__()  # A's user message is saved
    assert first.type == "thinking"

    # B's user message and reply are saved after A's user message, before A reads history.
    events_b = [e async for e in stream_turn(db, sample_user.id, "message B", llm_b, registry)]
    assert events_b[-1].type == "done"

    events_a = [e async for e in turn_a]
    assert events_a[-1].type == "done"

    first_call = llm_a.calls[0]
    assert first_call[-1]["role"] == "user"
    assert first_call[-1]["content"] == "message A"
    assert all("reply B" not in str(m.get("content")) for m in first_call)
    assert llm_b.calls[0][-1]["content"] == "message B"
