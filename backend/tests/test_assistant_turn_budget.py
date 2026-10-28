"""A turn has a realistic step budget, and says so when it runs out (issue #303).

The loop used to cap at five capability steps: discovery costs a model step, a
claim correction costs one, and a multi-intent ask can chain several tools, so an
ordinary request could exhaust the budget. On exhaustion the loop logged a
warning and persisted whatever partial text it had — possibly nothing — then
emitted ``done``: the user saw a silent empty reply with no signal that the turn
had been cut short.

Now the budget is ``MAX_CAPABILITY_STEPS = 12`` and exhaustion is explicit: an
SSE ``error`` event carries a helpful handoff message and the assistant transcript
is persisted with it, so the user always sees what was completed and can continue.
"""

import pytest

from app.ai.assistant import (
    MAX_CAPABILITY_STEPS,
    STEP_BUDGET_EXHAUSTED,
    get_assistant_llm,
    stream_turn,
)
from app.ai.capabilities import build_default_registry
from app.ai.llm import ChatChunk, ToolCall
from app.core.auth.service import create_token
from app.domains.conversation.service import get_or_create_active, list_messages


class ScriptedLLM:
    """Scripted model: yields each step's chunks in order, then repeats the last."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.calls = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        step = self.steps[min(self.calls, len(self.steps) - 1)]
        self.calls += 1
        for chunk in step:
            yield chunk


def _tool_step(index: int) -> list[ChatChunk]:
    return [
        ChatChunk(
            tool_call=ToolCall(id=f"call_{index}", name="tasks__list", arguments={"status": "open"})
        )
    ]


def test_the_step_budget_is_twelve():
    # 12 steps covers the real shape of a multi-intent ask: search (1) → loaded
    # tool (2/3) → a second tool or a claim correction (4/5) → answer (6), with
    # headroom for a no-match search or a retry. The old bound of 5 left no room
    # for discovery plus correction (ADR-0043 addendum, 2026-10-28).
    assert MAX_CAPABILITY_STEPS == 12


@pytest.mark.asyncio
async def test_a_ten_step_turn_completes_without_exhaustion(db, sample_user):
    # Nine tool steps then the answer: a long but ordinary turn.
    llm = ScriptedLLM(
        *[_tool_step(index) for index in range(1, 10)],
        [ChatChunk(text="Here they are.")],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "show me everything", llm, build_default_registry()
        )
    ]

    assert llm.calls == 10
    assert not any(event.type == "error" for event in events)
    assert events[-1].type == "done"
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(message.role, message.content) for message in messages] == [
        ("user", "show me everything"),
        ("assistant", "Here they are."),
    ]


@pytest.mark.asyncio
async def test_exhausting_the_budget_emits_an_error_and_persists_a_handoff(db, sample_user):
    # The model never answers: it burns every step on tool calls.
    llm = ScriptedLLM(_tool_step(1))

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "do a lot of things", llm, build_default_registry()
        )
    ]

    assert llm.calls == MAX_CAPABILITY_STEPS
    error = next(event for event in events if event.type == "error")
    assert error.text == STEP_BUDGET_EXHAUSTED
    assert "couldn't finish" in error.text
    assert "continue" in error.text
    # The error frame comes before the persisted transcript lands.
    assert events[-1].type == "done"
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [message.role for message in messages] == ["user", "assistant"]
    # Never a silent empty reply: the persisted message is the handoff.
    assert messages[-1].content == STEP_BUDGET_EXHAUSTED
    assert events[-1].message is not None
    assert events[-1].message.id == messages[-1].id


@pytest.mark.asyncio
async def test_exhaustion_persists_the_partial_reply_with_the_handoff(db, sample_user):
    # The model streamed some text before running out, so the handoff must keep
    # what it did say rather than replace it.
    llm = ScriptedLLM(
        [ChatChunk(text="Looking at your tasks."), *_tool_step(1)],
        _tool_step(2),
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "sort out my whole day", llm, build_default_registry()
        )
    ]

    assert any(event.type == "error" for event in events)
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assistant = [message for message in messages if message.role == "assistant"]
    assert len(assistant) == 1
    assert assistant[0].content.startswith("Looking at your tasks.")
    assert assistant[0].content.endswith(STEP_BUDGET_EXHAUSTED)


@pytest.mark.asyncio
async def test_the_turn_route_emits_the_exhaustion_error_frame(client, db, sample_user):
    from app.main import app

    app.dependency_overrides[get_assistant_llm] = lambda: ScriptedLLM(_tool_step(1))

    response = await client.post(
        "/api/conversation/turn",
        headers={"Authorization": f"Bearer {create_token(sample_user.id)}"},
        json={"message": "do a lot of things"},
    )

    assert response.status_code == 200
    assert "event: error" in response.text
    assert "couldn't finish" in response.text
    assert "event: done" in response.text

    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert messages[-1].role == "assistant"
    assert messages[-1].content == STEP_BUDGET_EXHAUSTED
