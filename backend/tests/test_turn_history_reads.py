"""An earlier reply that was answered from Capability reads carries a short note
of those reads in a later turn's model history (#564), so the model does not
disown a correct earlier answer as "not checked"."""

import pytest
from sqlalchemy import select

from app.ai.assistant import EARLIER_CALL_NOTE, stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk, ToolCall
from app.domains.conversation.models import Message


class ScriptedLLM:
    """Plays one scripted step per model call and records each call's messages."""

    def __init__(self, steps: list[list[ChatChunk]]):
        self.steps = list(steps)
        self.calls: list[list[dict]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.calls.append([dict(m) for m in messages])
        for chunk in self.steps.pop(0):
            yield chunk


async def _turn(db, user_id, text, llm, registry):
    events = [e async for e in stream_turn(db, user_id, text, llm, registry)]
    assert events[-1].type == "done"
    return events[-1].message


@pytest.mark.asyncio
async def test_later_turn_sees_note_of_earlier_reads(db, sample_user):
    registry = build_default_registry()
    turn_one = ScriptedLLM(
        [
            [
                ChatChunk(
                    tool_call=ToolCall(
                        id="toolu_search",
                        name="assistant__search_tools",
                        arguments={"query": "money"},
                    )
                )
            ],
            [ChatChunk(tool_call=ToolCall(id="toolu_1", name="finance__summary", arguments={}))],
            [ChatChunk(text="The summary shows -₹10,000 available.")],
        ]
    )
    reply_one = await _turn(db, sample_user.id, "Can I afford 5000?", turn_one, registry)
    assert reply_one.capability_calls == ["finance.summary"]

    turn_two = ScriptedLLM([[ChatChunk(text="Three small things.")]])
    await _turn(db, sample_user.id, "List three small things", turn_two, registry)

    history = turn_two.calls[0]
    assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant", "user"]
    assert history[0]["content"] == "Can I afford 5000?"
    call_message, tool_message, reply = history[1], history[2], history[3]
    # The note is a replayed call, never text inside the assistant's own words.
    assert not call_message.get("content")
    (replayed,) = call_message["tool_calls"]
    assert replayed["function"]["name"] == "finance__summary"
    assert replayed["id"] == tool_message["tool_call_id"]
    assert not replayed["id"].startswith("toolu_")
    assert tool_message["name"] == "finance__summary"
    # The note says the call returned data, so the reply after it is not
    # read as unchecked (#564).
    assert tool_message["content"] == EARLIER_CALL_NOTE
    assert "returned data" in tool_message["content"]
    assert reply == {"role": "assistant", "content": "The summary shows -₹10,000 available."}
    assert history[-1] == {"role": "user", "content": "List three small things"}


@pytest.mark.asyncio
async def test_turn_without_calls_adds_nothing(db, sample_user):
    registry = build_default_registry()
    reply_one = await _turn(
        db, sample_user.id, "hello", ScriptedLLM([[ChatChunk(text="hi there")]]), registry
    )
    assert reply_one.capability_calls is None

    turn_two = ScriptedLLM([[ChatChunk(text="ok")]])
    await _turn(db, sample_user.id, "again", turn_two, registry)
    assert turn_two.calls[0] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
        {"role": "user", "content": "again"},
    ]


@pytest.mark.asyncio
async def test_old_message_with_null_calls_adds_nothing(db, sample_user):
    registry = build_default_registry()
    await _turn(db, sample_user.id, "hello", ScriptedLLM([[ChatChunk(text="hi")]]), registry)
    # An existing row from before #564 has a null column.
    saved = (await db.execute(select(Message).where(Message.role == "assistant"))).scalar_one()
    saved.capability_calls = None
    await db.flush()

    turn_two = ScriptedLLM([[ChatChunk(text="ok")]])
    await _turn(db, sample_user.id, "again", turn_two, registry)
    assert [m["role"] for m in turn_two.calls[0]] == ["user", "assistant", "user"]
