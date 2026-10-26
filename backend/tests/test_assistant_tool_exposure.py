"""Every turn exposes the full visible Capability catalog (ADR-0041).

Per-turn keyword routing used to narrow the tool list to the namespaces the
user's message happened to match. On 2026-10-26 a production turn whose message
contained only the word "today" was offered the planner namespace and no task
tools, so the Assistant truthfully refused a task request; the follow-up
mentioning "tasks" got 43 tools. These tests drive ``stream_turn`` with a
scripted model and assert the tool set it is actually offered, so that
starvation cannot return.
"""

import pytest

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityRegistry
from app.ai.llm import ChatChunk, ToolCall
from app.domains.tasks.models import Task

# The exact first user message of the 2026-10-26 production conversation: its
# routing vocabulary matched only "today", so the turn was starved of tasks.*.
PRODUCTION_MESSAGE = (
    "Messages sent to jarvis in mobile not responding - This was an issue and I fixed it today"
)


class RecordingToolLLM:
    """Scripted model that records the tool set it was offered on each step.

    With a ``tool_name`` the first step calls that tool; the second step answers
    in text, so a two-step turn exercises the tool feedback path. Without one the
    turn answers immediately.
    """

    def __init__(self, tool_name: str | None = None, arguments: dict | None = None):
        self.tool_name = tool_name
        self.arguments = arguments or {}
        self.tools_seen: list[list[dict]] = []
        self._step = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.tools_seen.append(tools or [])
        self._step += 1
        if self.tool_name is not None and self._step == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="All done.")


def _tool_names(tools: list[dict]) -> set[str]:
    return {tool["function"]["name"] for tool in tools}


def _visible_tool_names(registry: CapabilityRegistry) -> set[str]:
    return _tool_names(registry.tool_definitions())


@pytest.mark.asyncio
async def test_every_step_is_offered_the_full_visible_catalog(db, sample_user):
    registry = build_default_registry()
    expected = _visible_tool_names(registry)
    db.add(Task(user_id=sample_user.id, title="Regression task", status="confirmed"))
    await db.flush()
    llm = RecordingToolLLM("tasks__list", {"status": "open"})

    events = [
        event async for event in stream_turn(db, sample_user.id, "hello there", llm, registry)
    ]

    assert events[-1].type == "done"
    # One step for the tool call, one for the follow-up answer.
    assert len(llm.tools_seen) == 2
    for step, tools in enumerate(llm.tools_seen):
        assert _tool_names(tools) == expected, f"step {step} was offered a narrowed catalog"


@pytest.mark.asyncio
async def test_hidden_capabilities_are_never_offered(db, sample_user):
    registry = build_default_registry()
    hidden = {capability.tool_name for capability in registry.all() if capability.hidden}
    assert hidden  # the registry still has hidden undo/restore tools to exclude
    llm = RecordingToolLLM()

    events = [event async for event in stream_turn(db, sample_user.id, "hello", llm, registry)]

    assert events[-1].type == "done"
    offered = _tool_names(llm.tools_seen[0])
    assert offered & hidden == set()
    assert "tasks__restore" not in offered
    assert "view__show" not in offered


@pytest.mark.asyncio
async def test_the_starved_production_message_is_offered_task_tools(db, sample_user):
    registry = build_default_registry()
    llm = RecordingToolLLM()

    events = [
        event async for event in stream_turn(db, sample_user.id, PRODUCTION_MESSAGE, llm, registry)
    ]

    assert events[-1].type == "done"
    offered = _tool_names(llm.tools_seen[0])
    assert offered == _visible_tool_names(registry)
    assert "tasks__create" in offered
    assert "tasks__complete" in offered
