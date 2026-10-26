"""Tool discovery: a compact core plus a searchable catalog on every turn (ADR-0043).

ADR-0041 made every turn expose all 67 visible Capability definitions — about
20k input tokens at every model step. Per-turn keyword routing had silently
starved the 2026-10-26 production turn of its task tools, so the fix then was
the full catalog. ADR-0043 keeps ADR-0041's guarantee that no Capability is
silently unavailable, but makes exposure lazy: a turn starts with a small core
plus ``assistant__search_tools``, and the model loads any other visible tool by
searching for it (a visible tool it names without searching still resolves).

These tests drive ``stream_turn`` with a scripted model and assert the tool set
it is actually offered on each step, including the exact production message that
used to be starved.
"""

import pytest
from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityRegistry
from app.ai.llm import ChatChunk, ToolCall
from app.ai.tool_discovery import CORE_TOOL_NAMES, SEARCH_TOOL_NAME
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task

# The exact first user message of the 2026-10-26 production conversation: its
# routing vocabulary matched only "today", so the turn was starved of tasks.*.
PRODUCTION_MESSAGE = (
    "Messages sent to jarvis in mobile not responding - This was an issue and I fixed it today"
)


class RecordingLLM:
    """Scripted model that records the tool names it was offered on each step."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.tools_seen: list[list[str]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.tools_seen.append(_tool_names(tools or []))
        step = self.steps[min(len(self.tools_seen) - 1, len(self.steps) - 1)]
        for chunk in step:
            yield chunk


def _tool_names(tools: list[dict]) -> list[str]:
    return [tool["function"]["name"] for tool in tools]


def _visible_tool_names(registry: CapabilityRegistry) -> set[str]:
    return {tool["function"]["name"] for tool in registry.tool_definitions()}


def _expected_initial_names(registry: CapabilityRegistry) -> list[str]:
    return [registry.get(name).tool_name for name in CORE_TOOL_NAMES] + [SEARCH_TOOL_NAME]


@pytest.mark.asyncio
async def test_a_turn_starts_with_the_core_and_the_discovery_tool(db, sample_user):
    registry = build_default_registry()
    llm = RecordingLLM([ChatChunk(text="Hello!")])

    events = [event async for event in stream_turn(db, sample_user.id, "hello", llm, registry)]

    assert events[-1].type == "done"
    offered = llm.tools_seen[0]
    assert offered == _expected_initial_names(registry)
    assert SEARCH_TOOL_NAME in offered
    # The reduced surface is the point: the full catalog is no longer sent.
    assert set(offered) != _visible_tool_names(registry)
    assert len(offered) < len(_visible_tool_names(registry))
    # The highest-evidence task writes are always available without a search.
    assert "tasks__create" in offered
    assert "tasks__complete" in offered


@pytest.mark.asyncio
async def test_a_normal_tool_call_does_not_expand_the_offered_tools(db, sample_user):
    registry = build_default_registry()
    expected = _expected_initial_names(registry)
    llm = RecordingLLM(
        [ChatChunk(tool_call=ToolCall(id="call_1", name="tasks__list", arguments={}))],
        [ChatChunk(text="You have no tasks.")],
    )

    events = [
        event async for event in stream_turn(db, sample_user.id, "show my tasks", llm, registry)
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 2
    assert llm.tools_seen[0] == expected
    assert llm.tools_seen[1] == expected


@pytest.mark.asyncio
async def test_a_search_loads_the_match_only_on_the_next_step(db, sample_user):
    registry = build_default_registry()
    initial = _expected_initial_names(registry)
    assert "goals__create" not in initial
    llm = RecordingLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_search",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "goals__create"},
                )
            )
        ],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_1", name="goals__create", arguments={"name": "Run a 10k"}
                )
            )
        ],
        [ChatChunk(text="Created the goal Run a 10k.")],
    )

    events = [
        event
        async for event in stream_turn(db, sample_user.id, "set a goal to run a 10k", llm, registry)
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 3
    assert llm.tools_seen[0] == initial
    assert llm.tools_seen[1] == initial + ["goals__create"]
    assert llm.tools_seen[2] == initial + ["goals__create"]
    goals = (await db.execute(select(Goal).where(Goal.user_id == sample_user.id))).scalars().all()
    assert [goal.name for goal in goals] == ["Run a 10k"]


@pytest.mark.asyncio
async def test_hidden_capabilities_are_never_offered(db, sample_user):
    registry = build_default_registry()
    hidden = {capability.tool_name for capability in registry.all() if capability.hidden}
    assert hidden  # the registry still has hidden undo/restore tools to exclude
    llm = RecordingLLM([ChatChunk(text="Hello.")])

    events = [event async for event in stream_turn(db, sample_user.id, "hello", llm, registry)]

    assert events[-1].type == "done"
    for offered in llm.tools_seen:
        assert set(offered) & hidden == set()
        assert "tasks__restore" not in offered
        assert "view__show" not in offered


@pytest.mark.asyncio
async def test_a_search_never_offers_a_hidden_capability(db, sample_user):
    registry = build_default_registry()
    hidden = {capability.tool_name for capability in registry.all() if capability.hidden}
    llm = RecordingLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_search", name=SEARCH_TOOL_NAME, arguments={"query": "restore"}
                )
            )
        ],
        [ChatChunk(text="Nothing to restore.")],
    )

    events = [
        event async for event in stream_turn(db, sample_user.id, "restore a task", llm, registry)
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 2
    assert set(llm.tools_seen[1]) & hidden == set()


@pytest.mark.asyncio
async def test_the_production_message_can_reach_tasks_create_through_discovery(db, sample_user):
    registry = build_default_registry()
    llm = RecordingLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_search",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "create task"},
                )
            )
        ],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_1",
                    name="tasks__create",
                    arguments={"title": "Fix mobile messages not responding"},
                )
            )
        ],
        [ChatChunk(text="I created the task 'Fix mobile messages not responding'.")],
    )

    events = [
        event async for event in stream_turn(db, sample_user.id, PRODUCTION_MESSAGE, llm, registry)
    ]

    assert events[-1].type == "done"
    # tasks.create is core: the production message can reach it without a search
    # even though the full catalog is no longer exposed.
    assert "tasks__create" in llm.tools_seen[0]
    tasks = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    assert [task.title for task in tasks] == ["Fix mobile messages not responding"]
    message = next(event.message for event in events if event.type == "done")
    assert message.content == "I created the task 'Fix mobile messages not responding'."
