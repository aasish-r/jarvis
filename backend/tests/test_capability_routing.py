"""Seam 1: deterministic Capability routing (ticket #32).

Each turn routes the user's message to one or more Capability namespaces and
exposes only those namespaces' tools to the model. These tests drive the turn
with a scripted model and inspect the tool set actually handed to
`stream_chat`, so they assert the external seam rather than router internals.
The namespaces are derived from the registry at call time, so a sibling branch
that registers a new domain is covered without editing this file.
"""

from dataclasses import replace

import pytest
from pydantic import BaseModel

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    Capability,
    CapabilityRegistry,
    CapabilityResult,
    PermissionScope,
)
from app.ai.capabilities.routing import CapabilityRouter
from app.ai.capabilities.routing_keywords import (
    NAMESPACE_ROUTING_KEYWORDS,
    with_route_tokens,
)
from app.ai.llm import ChatChunk, ToolCall


class _NoopInput(BaseModel):
    value: str | None = None


async def _noop_run(context, params):
    return CapabilityResult(output={"ok": True})


def _stub_capability(name: str, description: str) -> Capability:
    return Capability(
        name=name,
        description=description,
        input_schema=_NoopInput,
        permission_scope=PermissionScope.read,
        run=_noop_run,
    )


def _registry_with(*extra: Capability) -> CapabilityRegistry:
    # The registry rejects duplicate names, and some stubs intentionally shadow a
    # real Capability (the ``sleep.log`` stub overrides the registered one), so
    # merge by name with the extras taking precedence.
    by_name = {capability.name: capability for capability in build_default_registry().all()}
    for capability in extra:
        by_name[capability.name] = capability
    return CapabilityRegistry(list(by_name.values()))


SLEEP = _stub_capability("sleep.log", "Log the user's sleep duration and quality each night.")
FITNESS = _stub_capability("fitness.log", "Log a workout or fitness activity for the user.")


class RecordingToolLLM:
    """Scripted model that records the tool set it was offered on each step."""

    def __init__(self, tool_name: str | None = None, arguments: dict | None = None):
        self.tool_name = tool_name
        self.arguments = arguments or {}
        self.tools_seen: list[list[dict]] = []
        self.messages_seen: list[list[dict]] = []
        self._step = 0

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.tools_seen.append(tools or [])
        self.messages_seen.append(messages)
        self._step += 1
        if self.tool_name is not None and self._step == 1:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text="All done.")


def _tool_names(tools: list[dict]) -> set[str]:
    return {tool["function"]["name"] for tool in tools}


def test_router_narrows_to_the_matching_namespace():
    registry = _registry_with(SLEEP, FITNESS)

    decision = CapabilityRouter().route("show my tasks", registry)

    exposed = {capability.name for capability in decision.capabilities}
    assert "tasks" in decision.namespaces
    assert decision.matched is True
    assert "tasks.list" in exposed
    assert "sleep.log" not in exposed
    assert "fitness.log" not in exposed


def test_router_matches_multiple_namespaces_in_one_turn():
    registry = _registry_with(SLEEP, FITNESS)

    decision = CapabilityRouter().route("log my sleep and my fitness workout", registry)

    assert {"sleep", "fitness"} <= set(decision.namespaces)
    exposed = {capability.name for capability in decision.capabilities}
    assert {"sleep.log", "fitness.log"} <= exposed


def test_router_falls_back_to_the_full_catalog_when_nothing_matches():
    registry = _registry_with(SLEEP, FITNESS)

    decision = CapabilityRouter().route("hello there", registry)

    assert decision.matched is False
    assert {capability.name for capability in decision.capabilities} == {
        capability.name for capability in registry.all() if not capability.hidden
    }


def test_router_discovers_namespaces_from_the_registry():
    zebra = _stub_capability("zebra.track", "Track the user's zebra sightings.")
    registry = _registry_with(zebra)

    decision = CapabilityRouter().route("any zebra sightings today?", registry)

    assert "zebra" in decision.namespaces
    assert {c.name for c in decision.capabilities if c.name.startswith("zebra.")} == {"zebra.track"}


def test_router_keeps_only_safe_cross_cutting_capabilities_available_when_routing():
    registry = _registry_with(SLEEP, FITNESS)

    decision = CapabilityRouter().route("show my tasks", registry)

    exposed = {capability.name for capability in decision.capabilities}
    assert "assistant.report_limitation" in exposed
    assert "view.show" not in exposed


def test_goal_request_cannot_bypass_the_goal_capability_with_a_generic_view():
    decision = CapabilityRouter().route("show me my goals", build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert "goals.list" in exposed
    assert "view.show" not in exposed


def test_weight_logging_request_exposes_the_log_weight_capability():
    decision = CapabilityRouter().route("Log today's weight as 92.4kg", build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert "fitness.log_weight" in exposed


def test_calorie_deficit_request_exposes_the_deficit_capability():
    decision = CapabilityRouter().route(
        "Show me how my calorie deficit is going", build_default_registry()
    )

    assert "fitness.deficit" in {capability.name for capability in decision.capabilities}


def test_dinner_statement_routes_to_nutrition_without_the_full_catalog():
    decision = CapabilityRouter().route(
        "Had 240g watermelon also for dinner", build_default_registry()
    )

    assert decision.matched is True
    # Leading namespaces are the matched domain plus the cross-cutting ones
    # (assistant tools).
    assert set(decision.namespaces) == {"assistant", "nutrition"}
    assert "nutrition.log_meal" in {capability.name for capability in decision.capabilities}


# Regression: an ingredient-heavy meal description contains common English words
# ("low" in "low fat yoghurt") that once matched the settings description and
# narrowed the tool set to settings, hiding nutrition.log_meal from the model.
OATS_MEAL_MESSAGE = (
    "Had half of overnight oats made with 60g oats, 10g unsweetened cocoa powder, "
    "10g chia seeds, 30g honey, 350ml toned milk, 150g low fat greek yoghurt"
)


def test_ingredient_meal_statement_exposes_nutrition_tools():
    decision = CapabilityRouter().route(OATS_MEAL_MESSAGE, build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert "nutrition.log_meal" in exposed


def test_generic_description_word_does_not_route_a_meal_away_from_nutrition():
    decision = CapabilityRouter().route(OATS_MEAL_MESSAGE, build_default_registry())

    assert not (decision.matched and "settings" in decision.namespaces)


def test_meal_reassignment_statement_exposes_the_update_capability():
    for message in ("Move this meal to dinner", "Mark this meal as breakfast"):
        decision = CapabilityRouter().route(message, build_default_registry())
        exposed = {capability.name for capability in decision.capabilities}
        assert "nutrition.update_log" in exposed, message


# Regression: "show me today" once fell through to nutrition. Asking about the
# day is a planner intent, so the day-show capability must be exposed.
def test_day_request_routes_to_planner_and_exposes_the_day_show_capability():
    for message in ("show me my calendar", "show me today", "what's on my agenda"):
        decision = CapabilityRouter().route(message, build_default_registry())
        exposed = {capability.name for capability in decision.capabilities}
        assert "planner.show_day" in exposed, message
        assert "nutrition" not in decision.namespaces, message


def test_note_request_routes_to_notes_and_exposes_search():
    for message in ("suggest a date idea", "recommend a gift"):
        decision = CapabilityRouter().route(message, build_default_registry())
        exposed = {capability.name for capability in decision.capabilities}
        assert "notes" in decision.namespaces, message
        assert "notes.search" in exposed, message


def test_every_registered_namespace_is_reachable():
    registry = build_default_registry()

    for capability in registry.all():
        if capability.hidden:
            continue
        namespace = capability.name.split(".", 1)[0]
        decision = CapabilityRouter().route(f"please show me {namespace} information", registry)
        exposed = {c.name for c in decision.capabilities}
        assert capability.name in exposed, f"{capability.name} is unreachable"


@pytest.mark.asyncio
async def test_turn_narrows_the_exposed_tools_for_a_domain_request(db, sample_user):
    registry = _registry_with(SLEEP, FITNESS)
    llm = RecordingToolLLM("tasks__list", {"status": "open"})

    events = [
        event async for event in stream_turn(db, sample_user.id, "show my tasks", llm, registry)
    ]

    assert events[-1].type == "done"
    offered = _tool_names(llm.tools_seen[0])
    assert "tasks__list" in offered
    assert "sleep__log" not in offered
    assert "fitness__log" not in offered


@pytest.mark.asyncio
async def test_general_request_falls_back_to_all_tools_and_reaches_a_capability(db, sample_user):
    from app.domains.tasks.models import Task

    db.add(Task(user_id=sample_user.id, title="Regression task", status="confirmed"))
    await db.flush()
    registry = _registry_with(SLEEP, FITNESS)
    llm = RecordingToolLLM("tasks__list", {"status": "open"})

    events = [
        event async for event in stream_turn(db, sample_user.id, "hello there", llm, registry)
    ]

    assert _tool_names(llm.tools_seen[0]) == _tool_names(
        [capability.tool_definition() for capability in registry.all() if not capability.hidden]
    )
    view_events = [event for event in events if event.type == "view"]
    assert [event.view.component_id for event in view_events] == ["tasks.list"]


@pytest.mark.asyncio
async def test_calorie_deficit_turn_returns_a_deficit_view(db, sample_user):
    registry = build_default_registry()
    capability = registry.get("fitness.deficit")
    assert capability is not None
    llm = RecordingToolLLM(capability.tool_name, {"window": "7d"})

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "Show me how my calorie deficit is going", llm, registry
        )
    ]

    assert [event.view.component_id for event in events if event.type == "view"] == [
        "fitness.deficit"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("capability_name", "message", "arguments"),
    [
        ("tasks.list", "show my tasks", {"status": "open"}),
        (
            "assistant.report_limitation",
            "help me with something new",
            {"intent": "do a new thing"},
        ),
    ],
)
async def test_assistant_still_resolves_a_request_in_each_namespace(
    db, sample_user, capability_name, message, arguments
):
    registry = build_default_registry()
    capability = registry.get(capability_name)
    assert capability is not None
    llm = RecordingToolLLM(capability.tool_name, arguments)

    events = [event async for event in stream_turn(db, sample_user.id, message, llm, registry)]

    assert events[-1].type == "done"
    assert capability.tool_name in _tool_names(llm.tools_seen[0])
    tool_feedback = [
        message for call in llm.messages_seen for message in call if message.get("role") == "tool"
    ]
    assert tool_feedback
    assert all("Unknown capability" not in m["content"] for m in tool_feedback)


def test_every_namespace_synonym_survives_even_when_capabilities_declare_tokens():
    registry = build_default_registry()
    for namespace, synonyms in NAMESPACE_ROUTING_KEYWORDS.items():
        namespace_capabilities = [cap for cap in registry.all() if cap.namespace == namespace]
        assert namespace_capabilities, f"routing table names unknown namespace {namespace!r}"
        for capability in namespace_capabilities:
            assert synonyms <= capability.route_tokens, capability.name

    # The trap: a Capability declaring its own route_tokens must still receive
    # its namespace's curated synonyms, and every namespace's entry must survive
    # even when all of its Capabilities declare tokens of their own.
    declaring = [
        replace(capability, route_tokens=frozenset({"declared-token"}))
        for capability in registry.all()
    ]

    projected = with_route_tokens(declaring)
    for namespace, synonyms in NAMESPACE_ROUTING_KEYWORDS.items():
        namespace_capabilities = [cap for cap in projected if cap.namespace == namespace]
        assert namespace_capabilities, f"routing table names unknown namespace {namespace!r}"
        for capability in namespace_capabilities:
            assert synonyms <= capability.route_tokens, capability.name


def test_a_capability_keeps_its_own_tokens_and_gains_its_namespace_synonyms():
    meal = build_default_registry().get("nutrition.log_meal")
    assert meal is not None
    declaring = replace(meal, route_tokens=frozenset({"protein-shake"}))

    projected = with_route_tokens([declaring])[0]

    assert "protein-shake" in projected.route_tokens
    assert NAMESPACE_ROUTING_KEYWORDS["nutrition"] <= projected.route_tokens


def test_projected_route_tokens_contain_no_duplicates():
    meal = build_default_registry().get("nutrition.log_meal")
    assert meal is not None
    declaring = replace(meal, route_tokens=frozenset({"dinner", "protein-shake"}))

    tokens = with_route_tokens([declaring])[0].route_tokens

    assert len(tokens) == len(set(tokens))
    assert tokens == {"dinner", "protein-shake"} | NAMESPACE_ROUTING_KEYWORDS["nutrition"]


# --- Recurring-task capture (ticket #244) -----------------------------------
#
# The task namespace had no schedule vocabulary: "repeat"/"recurring"/"weekly"
# sat in the planner namespace, so "meditate every day" matched mental only and
# the model never saw tasks.create. The vocabulary is additive per namespace, so
# the domain the sentence is actually about stays exposed alongside tasks.
SCHEDULE_CAPTURE_MESSAGES = (
    "I want to work out every day",
    "meditate every day",
    "pay rent on the 1st",
)


@pytest.mark.parametrize("message", SCHEDULE_CAPTURE_MESSAGES)
def test_schedule_language_exposes_task_capture(message):
    decision = CapabilityRouter().route(message, build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert "tasks" in decision.namespaces, message
    assert "tasks.create" in exposed, message


def test_stop_repeat_language_exposes_the_task_capabilities():
    decision = CapabilityRouter().route("stop my daily workout", build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert "tasks" in decision.namespaces
    assert {"tasks.update", "tasks.delete"} <= exposed


def test_schedule_language_does_not_starve_the_other_namespace_it_names():
    decision = CapabilityRouter().route("meditate every day", build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    assert {"tasks", "mental"} <= set(decision.namespaces)
    assert "tasks.create" in exposed
    assert "mental.log_session" in exposed


@pytest.mark.parametrize("message", ("I slept badly last night", "had pasta for dinner"))
def test_schedule_keywords_do_not_pull_tasks_into_unrelated_turns(message):
    decision = CapabilityRouter().route(message, build_default_registry())

    assert "tasks" not in decision.namespaces, message


def test_recurring_tasks_request_exposes_task_reading():
    decision = CapabilityRouter().route("show my recurring tasks", build_default_registry())

    exposed = {capability.name for capability in decision.capabilities}
    # "recurring" is planner vocabulary too: matching stays per-namespace and
    # additive, so adding it to tasks does not starve the planner.
    assert {"tasks", "planner"} <= set(decision.namespaces)
    assert "tasks.list" in exposed
