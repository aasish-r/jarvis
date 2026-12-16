"""Client-executed tool discovery (ADR-0043).

The Assistant loop starts each turn with a small always-on core plus the
synthetic ``assistant__search_tools`` meta-tool. The full visible catalog is
still reachable — the model searches for a capability and the loop adds the
matched definitions to the next model step's ``tools`` array — so discovery is
additive, model-driven and recoverable, never the silent keyword prefilter
ADR-0041 deleted.

These tests cover the catalog mechanics (core set, manifest, ranking, limits,
dedupe, hidden tools) and the loop integration (initial surface, loading on the
next step, no-match recovery, direct visible calls).
"""

import json
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import litellm
import pytest
from sqlalchemy import select

from app.ai import tool_discovery
from app.ai.assistant import _system_prompt_for, stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityRegistry
from app.ai.llm import ChatChunk, ToolCall
from app.ai.tool_discovery import (
    CORE_TOOL_NAMES,
    SEARCH_TOOL_NAME,
    ToolDiscovery,
    core_tool_names,
)
from app.domains.goals.models import Goal
from app.domains.limitations.models import Limitation

# The product domains the empty-query manifest groups. The `assistant`
# namespace is the loop's own affordance namespace and is not listed. Every
# domain with at least one non-core visible Capability appears here, so a new
# read namespace (#301/#302) extends this set deliberately.
EXPECTED_MANIFEST_DOMAINS = {
    "tasks",
    "planner",
    "goals",
    "memory",
    "notes",
    "settings",
    "coaching",
    "fitness",
    "nutrition",
    "sleep",
    "journal",
    "reflections",
    "suggestions",
    "progress",
    "focus",
    "health",
    "finance",
}


def _tokens(payload) -> int:
    """Token estimate using the pinned litellm tokenizer mapping."""
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return litellm.token_counter(model="deepseek/deepseek-chat", text=text)


def _tool_names(definitions: list[dict]) -> list[str]:
    return [definition["function"]["name"] for definition in definitions]


def _initial_names(registry: CapabilityRegistry) -> list[str]:
    return [registry.get(name).tool_name for name in CORE_TOOL_NAMES] + [SEARCH_TOOL_NAME]


def _manifest_entries(payload: dict) -> dict[str, list[tuple[str, str, bool]]]:
    """Parse manifest lines into {domain: [(tool, description, loaded), …]}."""
    entries: dict[str, list[tuple[str, str, bool]]] = {}
    for domain, lines in payload["domains"].items():
        parsed: list[tuple[str, str, bool]] = []
        for line in lines:
            loaded = line.startswith("[loaded] ")
            text = line.removeprefix("[loaded] ")
            tool, _, description = text.partition(": ")
            parsed.append((tool, description, loaded))
        entries[domain] = parsed
    return entries


class ScriptedLLM:
    """Scripted model: yields each step's chunks in order, then repeats the last."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.tools_seen: list[list[str]] = []
        self.messages_seen: list[list[dict]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.tools_seen.append(_tool_names(tools or []))
        self.messages_seen.append(list(messages))
        step = self.steps[min(len(self.tools_seen) - 1, len(self.steps) - 1)]
        for chunk in step:
            yield chunk


# --- The core set -----------------------------------------------------------


def test_the_core_is_the_documented_nineteen_tools():
    registry = build_default_registry()

    # Core membership is declared on each Capability (ADR-0049): the tuple is
    # derived from the registry in registration order, so it cannot drift from
    # what the registry offers. The pinned tuple below is the 18 that must stay (memory__search joined
    # and learnings__create left in #552).
    assert core_tool_names(registry) == CORE_TOOL_NAMES
    assert len(CORE_TOOL_NAMES) == 18
    assert len(set(CORE_TOOL_NAMES)) == len(CORE_TOOL_NAMES)
    for name in CORE_TOOL_NAMES:
        capability = registry.get(name)
        assert capability is not None, f"core tool {name} is not registered"
        assert capability.core, f"core tool {name} must declare core=True"
        assert not capability.hidden, f"core tool {name} must not be hidden"
    # Production write evidence plus common reads by design (reads are not
    # audited in production) and report_limitation so gaps stay recordable.
    # memory.remember/list/search are core (ADR-0048, ADR-0060) so a durable fact,
    # a rule or a lesson needs no search; learnings.create left the core in #552.
    #
    # The order is part of the contract, not just the membership: this tuple is
    # the model-facing prompt prefix, so every turn's cache key covers it.
    # Reordering is a deliberate change that accepts one prompt-cache miss
    # (ADR-0049); adding a core tool means appending it here in registration order.
    assert CORE_TOOL_NAMES == (
        "tasks.list",
        "tasks.create",
        "tasks.complete",
        "tasks.bulk_complete",
        "planner.show_day",
        "planner.complete_slot",
        "planner.start_focus",
        "planner.finish_focus",
        "planner.create_slot",
        "memory.remember",
        "memory.list",
        "memory.search",
        "notes.search",
        "notes.add",
        "assistant.report_limitation",
        "coaching.board_context",
        "nutrition.log_meal",
        "journal.append",
    )


def test_initial_tools_are_the_core_plus_the_discovery_tool():
    registry = build_default_registry()

    definitions = tool_discovery.initial_tool_definitions(registry)

    assert _tool_names(definitions) == _initial_names(registry)
    assert len(definitions) == 19
    # The full visible catalog is not sent up front; it is what search replaces.
    assert len(definitions) < len(registry.tool_definitions())


def test_the_core_and_meta_tool_fit_the_token_budget():
    discovery = ToolDiscovery(build_default_registry())

    budget = _tokens(discovery.tool_definitions())

    assert budget <= 6000, f"core + meta cost {budget} tokens"


def test_missing_core_tools_are_reported_but_do_not_break_the_turn():
    registry = build_default_registry()
    partial = CapabilityRegistry([registry.get("tasks.create")])

    discovery = ToolDiscovery(partial)

    assert "tasks.create" not in discovery.missing_core_tools
    assert "tasks.list" in discovery.missing_core_tools
    assert _tool_names(discovery.tool_definitions()) == ["tasks__create", SEARCH_TOOL_NAME]


# --- The empty-query manifest ----------------------------------------------


def test_the_manifest_lists_all_product_domains_and_every_visible_tool():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({})

    assert payload["status"] == "manifest"
    assert set(payload["domains"]) == EXPECTED_MANIFEST_DOMAINS
    entries = _manifest_entries(payload)
    listed = {tool for domain_entries in entries.values() for tool, _, _ in domain_entries}
    visible = {
        capability.tool_name
        for capability in registry.all()
        if not capability.hidden and not capability.name.startswith("assistant.")
    }
    assert listed == visible
    # Total discoverability: every non-core visible tool is named.
    non_core = {
        capability.tool_name
        for capability in registry.all()
        if not capability.hidden and capability.name not in CORE_TOOL_NAMES
    }
    assert non_core <= listed
    assert (
        len(listed) == 91
    )  # planner.cancel_slot +1 (ADR-0064); create_focus_session folded into finish_focus -1 (ADR-0065); #574 +1 (finance.annotate_transactions); #550 removed mental.*; #552 added memory.search; #555 health.log_episode
    # and removed guidelines.* and learnings.*; #558 finance.set_salary; #557 focus.week;
    # #563 finance.rename_account; #575 journal.settle_note
    assert all(
        description for domain_entries in entries.values() for _, description, _ in domain_entries
    )
    # Core entries are marked loaded so the model knows it can call them now.
    loaded = {
        tool
        for domain_entries in entries.values()
        for tool, _, is_loaded in domain_entries
        if is_loaded
    }
    # report_limitation is core but lives in the unlisted assistant namespace.
    assert loaded == {
        registry.get(name).tool_name
        for name in CORE_TOOL_NAMES
        if not name.startswith("assistant.")
    }
    # The journal namespace mixes the core append write with the #301 reads.
    assert [tool for tool, _, _ in entries["journal"]] == [
        "journal__append",
        "journal__read",
        "journal__search",
        "journal__settle_note",
    ]
    assert entries["journal"][0][2] is True
    assert entries["journal"][1][2] is False


def test_the_manifest_fits_its_token_budget():
    payload = ToolDiscovery(build_default_registry()).search({})

    tokens = _tokens(payload)

    # The manifest is one line per visible tool, so its size is the catalog's
    # size in miniature. The Money surface (#326) added five listed tools
    # (87 -> 92 listed, 88 -> 93 visible) and ~136 tokens to the then
    # ~2,234-token manifest; measured with it (after the review fixes): 2,373
    # tokens. The ceiling moved with them (recorded in the ADR-0042 addendum)
    # rather than trimming real tool descriptions to dodge the guard.
    assert 800 <= tokens <= 2420, f"manifest cost {tokens} tokens"


def test_the_manifest_marks_a_tool_loaded_after_search():
    registry = build_default_registry()
    discovery = ToolDiscovery(registry)

    discovery.search({"query": "goals.create"})
    entries = _manifest_entries(discovery.search({}))

    goals = {tool: loaded for tool, _, loaded in entries["goals"]}
    assert goals["goals__create"] is True


def test_no_arguments_is_the_same_as_an_empty_query():
    registry = build_default_registry()

    assert (
        ToolDiscovery(registry).search()["domains"]
        == (ToolDiscovery(registry).search({"query": ""})["domains"])
    )


# --- Query search ----------------------------------------------------------


@pytest.mark.parametrize("query", ["weight", "goals", "notes", "sleep", "focus", "settings"])
def test_search_is_deterministic(query):
    registry = build_default_registry()

    first = ToolDiscovery(registry).search({"query": query})
    second = ToolDiscovery(registry).search({"query": query})

    assert first == second
    assert first["matches"]


def test_every_visible_non_core_tool_is_discoverable_by_exact_name():
    registry = build_default_registry()
    visible = [
        capability
        for capability in registry.all()
        if not capability.hidden and capability.name not in CORE_TOOL_NAMES
    ]
    assert (
        len(visible) == 74
    )  # planner.cancel_slot +1 (ADR-0064); create_focus_session folded into finish_focus -1 (ADR-0065); #574 +1 (finance.annotate_transactions); #552 removed guidelines.* and learnings.* (6 non-core); #555 +1; #558 +1; #557 +1;
    # #563 +1 (finance.rename_account); #575 +1 (journal.settle_note)

    for capability in visible:
        discovery = ToolDiscovery(registry)
        payload = discovery.search({"query": capability.name})
        assert payload["status"] == "loaded", capability.name
        assert payload["matches"][0]["tool"] == capability.tool_name
        assert payload["matches"][0]["loaded"] is True
        assert capability.tool_name in _tool_names(discovery.tool_definitions())

        # The provider-safe name form works too (that is what manifests show).
        by_provider_name = ToolDiscovery(registry).search({"query": capability.tool_name})
        assert by_provider_name["matches"][0]["tool"] == capability.tool_name


def test_core_tools_are_discoverable_too_and_reported_loaded():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({"query": "tasks.create"})

    assert payload["status"] == "loaded"
    assert len(payload["matches"]) == 1
    assert payload["matches"][0]["tool"] == "tasks__create"
    assert payload["matches"][0]["loaded"] is True


def test_save_it_as_a_learning_is_answered_by_memory_not_a_note():
    """Production 2026-10-27: "Save it as a learning" became a note.

    Learnings are lesson memories now (#552): no ``learnings__*`` tool exists, and
    ``memory__remember`` is in the core, so the request needs no search at all.
    """
    registry = build_default_registry()
    discovery = ToolDiscovery(registry)

    names = _tool_names(discovery.tool_definitions())

    assert "memory__remember" in names
    assert not any(name.startswith(("learnings__", "guidelines__")) for name in names)
    assert registry.get("learnings.create") is None
    assert registry.get("guidelines.list") is None


def test_name_matches_rank_above_description_matches():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({"query": "weight"})

    tools = [match["tool"] for match in payload["matches"]]
    name_matches = [tool for tool in tools if "weight" in tool]
    # Name matches weigh more than description matches; the exact set of
    # description-only hits depends on Capability wording, so do not pin it.
    assert name_matches == ["fitness__log_weight", "fitness__weight_trend"]
    description_only = [tool for tool in tools if "weight" not in tool]
    if description_only:
        assert tools.index(name_matches[-1]) < tools.index(description_only[0])


def test_domain_filter_narrows_the_search():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({"query": "log", "domain": "sleep"})

    assert payload["status"] == "loaded"
    assert all(match["tool"].startswith("sleep__") for match in payload["matches"])
    assert "sleep__log" in [match["tool"] for match in payload["matches"]]


def test_an_unknown_domain_returns_an_explicit_no_match():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({"query": "log", "domain": "nope"})

    assert payload["status"] == "no_matches"
    assert "not one of the available domains" in payload["message"]
    assert set(payload["available_domains"]) == EXPECTED_MANIFEST_DOMAINS


def test_no_match_tells_the_model_how_to_recover():
    registry = build_default_registry()

    payload = ToolDiscovery(registry).search({"query": "quantum flux capacitor"})

    assert payload["status"] == "no_matches"
    assert "matches" not in payload
    assert "broader or different" in payload["message"]
    assert "no query" in payload["message"]
    assert set(payload["available_domains"]) == EXPECTED_MANIFEST_DOMAINS


def test_limit_is_respected_and_defaults_to_six():
    registry = build_default_registry()

    default = ToolDiscovery(registry).search({"query": "tasks"})
    limited = ToolDiscovery(registry).search({"query": "tasks", "limit": 2})

    assert len(default["matches"]) == 6
    assert len(limited["matches"]) == 2


def test_an_out_of_range_limit_returns_a_recoverable_error():
    payload = ToolDiscovery(build_default_registry()).search({"limit": 99})

    assert payload["status"] == "invalid_arguments"
    assert "no arguments" in payload["message"]


# --- Loading: dedupe and the total cap -------------------------------------


def test_loading_the_same_tool_twice_dedupes():
    discovery = ToolDiscovery(build_default_registry())

    first = discovery.search({"query": "goals.create"})
    after_first = discovery.tool_definitions()
    second = discovery.search({"query": "goals.create"})

    assert first["matches"][0]["loaded"] is True
    assert second["matches"][0]["loaded"] is True
    assert discovery.loaded_names == ["goals.create"]
    assert discovery.tool_definitions() == after_first
    assert "already loaded" in second["message"]


def test_the_total_loaded_tool_cap_is_enforced_with_an_explicit_message():
    registry = build_default_registry()
    # 18 core + 1 meta leaves room for exactly 2 loaded tools. The goals domain
    # is entirely non-core, so the first four matches must consume that room and
    # trip the cap regardless of how the other descriptions are worded.
    discovery = ToolDiscovery(registry, max_tool_definitions=21)

    payload = discovery.search({"query": "goals", "domain": "goals"})

    assert payload["capped"] is True
    assert payload["status"] == "loaded"
    assert "tool limit (21) is reached" in payload["message"]
    assert len(discovery.tool_definitions()) == 21
    assert len(discovery.loaded_names) == 2


# --- Hidden capabilities ---------------------------------------------------


def test_hidden_capabilities_are_never_listed_or_searchable():
    registry = build_default_registry()
    hidden = {capability.tool_name for capability in registry.all() if capability.hidden}
    assert hidden

    discovery = ToolDiscovery(registry)
    entries = _manifest_entries(discovery.search({}))
    listed = {tool for domain_entries in entries.values() for tool, _, _ in domain_entries}
    assert listed & hidden == set()

    for capability in registry.all():
        if not capability.hidden:
            continue
        payload = discovery.search({"query": capability.name})
        assert capability.tool_name not in [match["tool"] for match in payload.get("matches", [])]
    # A keyword search that would fit hidden restore/undo tools never returns them.
    for payload in (
        ToolDiscovery(registry).search({"query": "restore", "limit": 10}),
        ToolDiscovery(registry).search({"query": "undo", "limit": 10}),
        ToolDiscovery(registry).search({"query": "view", "limit": 10}),
    ):
        assert hidden & {match["tool"] for match in payload.get("matches", [])} == set()
    assert hidden.isdisjoint(_tool_names(discovery.tool_definitions()))


# --- The loop: search → load → call ----------------------------------------


@pytest.mark.asyncio
async def test_a_turn_starts_with_the_core_and_the_discovery_tool(db, sample_user):
    llm = ScriptedLLM([ChatChunk(text="Hello!")])

    events = [
        event
        async for event in stream_turn(db, sample_user.id, "hello", llm, build_default_registry())
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 1
    assert llm.tools_seen[0] == _initial_names(build_default_registry())


@pytest.mark.asyncio
async def test_search_loads_the_matched_tool_for_the_next_step(db, sample_user):
    llm = ScriptedLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_search",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "goals.create"},
                )
            )
        ],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_create", name="goals__create", arguments={"name": "Run a 10k"}
                )
            )
        ],
        [ChatChunk(text="Created the goal Run a 10k.")],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "set a goal to run a 10k", llm, build_default_registry()
        )
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 3
    assert "goals__create" not in llm.tools_seen[0]
    assert llm.tools_seen[1] == llm.tools_seen[0] + ["goals__create"]
    assert llm.tools_seen[2] == llm.tools_seen[1]
    goals = (await db.execute(select(Goal).where(Goal.user_id == sample_user.id))).scalars().all()
    assert [goal.name for goal in goals] == ["Run a 10k"]


@pytest.mark.asyncio
async def test_a_no_match_search_is_recoverable_within_the_step_cap(db, sample_user):
    # Search miss → search hit → call → answer is four of MAX_CAPABILITY_STEPS (12),
    # so a retry after a miss stays comfortably inside the budget (issue #303).
    llm = ScriptedLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_miss",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "flibbertigibbet"},
                )
            )
        ],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_hit",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "goals.create"},
                )
            )
        ],
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_create", name="goals__create", arguments={"name": "Read 12 books"}
                )
            )
        ],
        [ChatChunk(text="Created the goal Read 12 books.")],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "help me set a reading goal", llm, build_default_registry()
        )
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 4
    assert llm.tools_seen[1] == _initial_names(build_default_registry())
    assert llm.tools_seen[2] == llm.tools_seen[1] + ["goals__create"]
    goals = (await db.execute(select(Goal).where(Goal.user_id == sample_user.id))).scalars().all()
    assert [goal.name for goal in goals] == ["Read 12 books"]
    # A no-match search is a normal, recoverable result — not a limitation.
    limitations = (await db.execute(select(Limitation))).scalars().all()
    assert limitations == []


@pytest.mark.asyncio
async def test_an_unloaded_but_visible_tool_named_directly_still_executes(db, sample_user):
    # Additive discovery, not an access gate: a visible Capability the model
    # names without searching resolves through the trust spine as before.
    llm = ScriptedLLM(
        [ChatChunk(tool_call=ToolCall(id="call_1", name="notes__lists", arguments={}))],
        [ChatChunk(text="Here are your note lists.")],
    )

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "what note lists do I have?", llm, build_default_registry()
        )
    ]

    assert events[-1].type == "done"
    assert "notes__lists" not in llm.tools_seen[0]
    assert not any(event.type == "error" for event in events)


@pytest.mark.asyncio
async def test_several_searches_in_one_step_load_every_match_once(db, sample_user):
    registry = build_default_registry()
    goals = [
        capability
        for capability in registry.all()
        if not capability.hidden and capability.name.startswith("goals.")
    ]
    calls = [
        ChatChunk(
            tool_call=ToolCall(
                id=f"call_{index}", name=SEARCH_TOOL_NAME, arguments={"query": capability.name}
            )
        )
        for index, capability in enumerate(goals)
    ]
    llm = ScriptedLLM(calls, [ChatChunk(text="You can manage your goals anytime.")])

    events = [
        event async for event in stream_turn(db, sample_user.id, "what can you do?", llm, registry)
    ]

    assert events[-1].type == "done"
    assert len(llm.tools_seen) == 2
    offered = llm.tools_seen[1]
    assert len(offered) == len(set(offered))
    for capability in goals:
        assert capability.tool_name in offered
    assert len(offered) <= tool_discovery.MAX_TOOL_DEFINITIONS


class _MessageListHandler(logging.Handler):
    """Collects rendered log messages on the discovery logger itself.

    A handler on the module logger (not ``caplog`` on the root logger) keeps
    this independent of other tests that call ``configure_logging`` and replace
    the root handlers.
    """

    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.mark.asyncio
async def test_the_search_decision_is_logged_at_info(db, sample_user):
    logger = tool_discovery.logger
    handler = _MessageListHandler()
    previous_handlers = logger.handlers[:]
    previous_level = logger.level
    previous_propagate = logger.propagate
    previous_disabled = logger.disabled
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    # The alembic migration tests call fileConfig(disable_existing_loggers=True),
    # which can leave loggers disabled for later tests on the same worker.
    logger.disabled = False
    llm = ScriptedLLM(
        [
            ChatChunk(
                tool_call=ToolCall(
                    id="call_search",
                    name=SEARCH_TOOL_NAME,
                    arguments={"query": "fitness.log_weight", "domain": "fitness"},
                )
            )
        ],
        [ChatChunk(text="Here is your weight trend.")],
    )
    try:
        events = [
            event
            async for event in stream_turn(
                db, sample_user.id, "how is my weight doing?", llm, build_default_registry()
            )
        ]
    finally:
        logger.handlers = previous_handlers
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        logger.disabled = previous_disabled

    assert events[-1].type == "done"
    logs = "\n".join(handler.messages)
    assert "Tool discovery query='fitness.log_weight' domain='fitness'" in logs
    assert "fitness.log_weight" in logs
    assert "count=1" in logs


def test_the_system_prompt_teaches_discovery():
    moment = datetime(2026, 10, 26, 14, 30, tzinfo=ZoneInfo("Asia/Kolkata"))

    prompt = _system_prompt_for(moment)

    assert SEARCH_TOOL_NAME in prompt
    assert "already loaded" in prompt
    assert "never tell the user a capability does not exist" in prompt.lower()
    assert "never call assistant__report_limitation" in prompt.lower()


def test_the_meta_tool_answers_to_both_name_forms():
    assert tool_discovery.is_search_tool_call(SEARCH_TOOL_NAME)
    assert tool_discovery.is_search_tool_call("assistant.search_tools")
    assert not tool_discovery.is_search_tool_call("tasks__create")


def test_attach_tasks_to_a_running_focus_session_surfaces_the_slot_update():
    """Production 2026-10-31: the model told the user it could not attach tasks.

    The user said "session"; the only tool that can edit an existing slot's task
    list was named and described in "slot" vocabulary, so the natural query
    (``start focus session with tasks attached``) did not return it (it ranked
    39th of 40, and the default limit is 6) and the model created a second block
    instead. The description now carries the user's words, so the edit tool is
    one of the loaded matches for the sentence a user actually says.
    """
    registry = build_default_registry()

    for query in (
        "attach these tasks to the running focus session",
        "add these tasks to my running focus session",
        "move these tasks to the running focus session",
    ):
        discovery = ToolDiscovery(registry)
        payload = discovery.search({"query": query})

        assert payload["status"] == "loaded", query
        assert "planner__update_slot" in [match["tool"] for match in payload["matches"]], query
        assert "planner__update_slot" in _tool_names(discovery.tool_definitions()), query


def test_a_bills_question_finds_the_read_that_sets_bills_aside():
    """Staging 2026-12-13 (e2e Money S8): "can I afford next month's bills?" got
    "I don't see any upcoming bills".

    The model searched ``bills budget upcoming payments``; finance.summary, whose
    after-salary answer sets the bills due aside, was described without the word
    "bills", so only finance.annotate_transactions matched and the model answered
    from transactions. The description now carries the user's words.
    """
    registry = build_default_registry()

    for query in (
        "bills budget upcoming payments",
        "can I afford next month's bills",
        "upcoming bills",
    ):
        discovery = ToolDiscovery(registry)
        payload = discovery.search({"query": query})

        assert payload["status"] == "loaded", query
        assert "finance__summary" in [match["tool"] for match in payload["matches"]], query
