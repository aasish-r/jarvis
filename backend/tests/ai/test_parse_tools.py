"""Tests for the one-shot tool-shaped parse harness (ADR-0047).

The harness asks a fake LLM for one tool call and validates its arguments. These
tests prove the shaping (Capability schema reuse), the bounded failure path (one
repair, then structured fallback), and that nothing side-effecting is reachable
from the module.
"""

import inspect
from datetime import date

import pytest
from pydantic import BaseModel

from app.ai.capabilities.tasks import (
    create_task_capability,
    list_tasks_capability,
)
from app.ai.llm import ToolCall
from app.ai.parse_tools import (
    FALLBACK_INSTRUCTION,
    PARSE_INSTRUCTION,
    ToolShape,
    build_tool_shape,
    parse_with_tool,
    render_context,
)
from app.ai.task_filter_parser import _FILTER_PARSE_SHAPE
from app.ai.task_parser import _TASK_PARSE_SHAPE, ParsedTaskDraft


class Greeting(BaseModel):
    name: str
    count: int | None = None


GREETING_SHAPE = ToolShape(
    tool={"type": "function", "function": {"name": "greet", "parameters": {}}},
    model=Greeting,
    instruction="Fill the greeting.",
)


class FakeLLM:
    """A scripted LLM: one queued tool result per call, one queued fallback."""

    def __init__(self, tool_results: list[ToolCall | None], fallback: BaseModel | str = ""):
        self._tool_results = list(tool_results)
        self._fallback = fallback
        self.tool_calls: list[dict] = []
        self.completes: list[dict] = []

    async def complete_tool_call(self, prompt, tools, system_prompt=None):
        self.tool_calls.append({"prompt": prompt, "tools": tools, "system_prompt": system_prompt})
        return self._tool_results.pop(0)

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.completes.append(
            {
                "prompt": prompt,
                "response_model": response_model,
                "system_prompt": system_prompt,
            }
        )
        return self._fallback

    def stream(self, prompt, system_prompt=None):
        raise NotImplementedError

    def stream_chat(self, messages, system_prompt=None, tools=None):
        raise NotImplementedError


def call(arguments: dict, name: str = "greet") -> ToolCall:
    return ToolCall(id="call_1", name=name, arguments=arguments)


# --- tool shape: the Capability's schema is the shape authority -------------


def test_task_shape_is_the_create_tool_plus_the_four_parse_fields():
    shape = _TASK_PARSE_SHAPE

    function = shape.tool["function"]
    assert function["name"] == create_task_capability.tool_name == "tasks__create"
    assert function["description"] == create_task_capability.description

    parameters = function["parameters"]
    properties = parameters["properties"]
    # The create fields are inherited, never retyped.
    for field in (
        "title",
        "priority",
        "life_area",
        "goal_id",
        "due_date",
        "scheduled_date",
        "estimated_minutes",
        "repeat",
    ):
        assert field in properties, field
    # A parse cannot confirm a duplicate and has no response field for a
    # description, so those create arguments are not advertised (ADR-0047).
    assert "confirm_similar" not in properties
    assert "description" not in properties
    # The parse-only inference fields are additive.
    for field in (
        "scheduled_time",
        "effort_level",
        "effort_category",
        "ai_reasoning",
    ):
        assert field in properties, field
    assert parameters["required"] == ["title"]
    # The provider schema trims pydantic titles/docstrings (ADR-0042).
    assert "title" not in parameters


def test_filter_shape_is_the_list_tool_with_a_goal_name_and_string_dates():
    shape = _FILTER_PARSE_SHAPE

    function = shape.tool["function"]
    assert function["name"] == list_tasks_capability.tool_name == "tasks__list"
    properties = function["parameters"]["properties"]
    for field in (
        "status",
        "priority",
        "life_area",
        "goal_id",
        "query",
        "unscheduled",
        "recurring",
    ):
        assert field in properties, field
    assert "goal_name" in properties
    # A parse never chooses a view; the list tool's view is not a filter field.
    assert "view" not in properties
    # A sentence says "tomorrow", not an ISO date: the bounds accept a string and
    # the deterministic post-pass resolves them.
    for field in ("due_after", "due_before", "scheduled_after", "scheduled_before"):
        branches = properties[field].get("anyOf", [])
        assert {"type": "string"} in branches, field


def test_instruction_defaults_to_the_shared_prefix_and_can_be_extended():
    default_shape = build_tool_shape(create_task_capability, ParsedTaskDraft)
    assert default_shape.instruction == PARSE_INSTRUCTION

    extended = build_tool_shape(
        create_task_capability, ParsedTaskDraft, instruction="extra guidance"
    )
    assert extended.instruction == "extra guidance"


def test_render_context_carries_today_goals_and_the_request():
    context = render_context(
        text="work out 3 times a week",
        goals=[{"id": "g1", "name": "Get fit"}],
        today=date(2026, 10, 27),
    )

    assert "Today's date: 2026-10-27" in context
    assert "Get fit" in context
    assert "Request: work out 3 times a week" in context

    empty = render_context(text="call amma")
    assert "Today's date: not specified" in empty
    assert "No active goals." in empty


# --- one call on the happy path, then the bounded failure path --------------


@pytest.mark.asyncio
async def test_happy_path_is_one_tool_call_and_nothing_executed():
    llm = FakeLLM([call({"name": "Aram", "count": 2})])

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet aram twice")

    assert result == Greeting(name="Aram", count=2)
    assert len(llm.tool_calls) == 1
    assert llm.completes == []
    assert llm.tool_calls[0]["tools"] == [GREETING_SHAPE.tool]
    assert llm.tool_calls[0]["system_prompt"] == "Fill the greeting."
    assert llm.tool_calls[0]["prompt"] == "greet aram twice"


@pytest.mark.asyncio
async def test_no_tool_call_falls_back_to_structured_output():
    llm = FakeLLM([None], fallback=Greeting(name="fallback"))

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet someone")

    assert result == Greeting(name="fallback")
    assert len(llm.tool_calls) == 1
    assert len(llm.completes) == 1
    fallback = llm.completes[0]
    assert fallback["response_model"] is Greeting
    assert fallback["prompt"] == "greet someone"
    # The fallback must not repeat the "call the tool" framing: JSON mode only.
    assert fallback["system_prompt"].startswith(FALLBACK_INSTRUCTION)
    assert "Fill the greeting." in fallback["system_prompt"]
    assert "Call the tool" not in fallback["system_prompt"]


@pytest.mark.asyncio
async def test_invalid_arguments_get_exactly_one_repair_then_succeed():
    llm = FakeLLM([call({}), call({"name": "Aram"})])

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet aram")

    assert result == Greeting(name="Aram")
    assert len(llm.tool_calls) == 2
    assert llm.completes == []
    repair_prompt = llm.tool_calls[1]["prompt"]
    assert "greet aram" in repair_prompt
    assert "Validation error" in repair_prompt
    assert "correct the tool arguments" in repair_prompt
    # The repair re-sends the same one tool.
    assert llm.tool_calls[1]["tools"] == [GREETING_SHAPE.tool]


@pytest.mark.asyncio
async def test_invalid_arguments_twice_fall_back_to_structured_output():
    llm = FakeLLM([call({}), call({})], fallback=Greeting(name="fallback"))

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet someone")

    assert result == Greeting(name="fallback")
    assert len(llm.tool_calls) == 2
    assert len(llm.completes) == 1


@pytest.mark.asyncio
async def test_a_repair_that_returns_no_call_falls_back():
    llm = FakeLLM([call({}), None], fallback=Greeting(name="fallback"))

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet someone")

    assert result == Greeting(name="fallback")
    assert len(llm.tool_calls) == 2
    assert len(llm.completes) == 1


# --- the module can never execute a Capability or touch the trust spine -----

BANNED_IMPORTS = (
    "app.ai.trust",
    "app.ai.assistant",
    "app.domains.conversation",
    "app.core.pending",
    "app.core.effects",
)


def test_parse_tools_never_imports_a_side_effecting_seam():
    import app.ai.parse_tools as parse_tools

    source = inspect.getsource(parse_tools)
    for banned in BANNED_IMPORTS:
        assert banned not in source, banned
    # It reaches the model through the protocol and builds shapes from a
    # Capability's declaration — it never calls a runner.
    assert ".run(" not in source
    assert "CapabilityContext" not in source


@pytest.mark.asyncio
async def test_a_mismatched_tool_name_falls_back_instead_of_validating():
    """A call for some other tool is not this Capability's arguments."""
    llm = FakeLLM(
        [call({"name": "Aram"}, name="tasks__create")], fallback=Greeting(name="fallback")
    )

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet aram")

    assert result == Greeting(name="fallback")
    # The mismatched call was not validated into the draft; only the fallback ran.
    assert len(llm.tool_calls) == 1
    assert len(llm.completes) == 1


@pytest.mark.asyncio
async def test_a_mismatched_repair_call_falls_back_instead_of_validating():
    llm = FakeLLM(
        [call({}), call({"name": "Aram"}, name="tasks__create")],
        fallback=Greeting(name="fallback"),
    )

    result = await parse_with_tool(llm, GREETING_SHAPE, "greet aram")

    assert result == Greeting(name="fallback")
    assert len(llm.tool_calls) == 2
    assert len(llm.completes) == 1
