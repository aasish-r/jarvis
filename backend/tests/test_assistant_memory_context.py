"""What Jarvis knows reaches the model by domain (#552, ADR-0060).

Pins the two loading seams:

* the **Everywhere** block: at most 8 memories, placed before the clock and free of
  anything that changes with time, so two turns with no memory change share the
  system prompt up to the clock (AC7);
* the **attach** seam: a Capability tagged with ``memory_domain`` carries that
  domain's memories on its first successful result in a turn, once per domain; an
  untagged Capability carries none (the loading behind AC2, AC3 and AC4).
"""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel

from app.ai.assistant import _system_prompt_for, stream_turn
from app.ai.capabilities import CapabilityRegistry, build_default_registry
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
)
from app.ai.llm import ChatChunk, ToolCall
from app.ai.turn_context import HEADER, MEMORY_CONTEXT_KEY, PAUSED, build
from app.domains.memory import service as memory_service
from app.domains.memory.models import Memory
from app.domains.settings.service import get_or_create

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 10, 26, 9, 0, tzinfo=TZ)  # a Monday morning
CLOCK = "Right now, as this message arrives, the user's current local date and time is"


class _CapturingLLM:
    def __init__(self):
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        yield ChatChunk(text="Noted.")


def _memory(user_id: str, text: str, **kwargs) -> Memory:
    return Memory(user_id=user_id, text=text, category=kwargs.pop("category", "other"), **kwargs)


# --- The Everywhere block -----------------------------------------------------


@pytest.mark.asyncio
async def test_build_is_empty_without_everywhere_memories(db, sample_user):
    db.add(_memory(sample_user.id, "Passport expires March 2031", domain="looked_up"))
    db.add(_memory(sample_user.id, "No meetings before 10", domain="planning", kind="rule"))
    await db.flush()

    assert await build(db, sample_user.id, NOW) == ""


@pytest.mark.asyncio
async def test_build_carries_only_everywhere_memories_with_their_kind(db, sample_user):
    db.add(_memory(sample_user.id, "Call me Ash", domain="everywhere", kind="preference"))
    db.add(
        _memory(
            sample_user.id,
            "Focus 4 hours a day",
            domain="everywhere",
            kind="rule",
            schedule={"weekdays": [0, 1, 2, 3, 4]},
        )
    )
    db.add(_memory(sample_user.id, "Chai usually costs Rs 20", category="money"))
    db.add(_memory(sample_user.id, "Arjun is my brother", category="person"))
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert block.startswith(HEADER)
    assert "- [preference] Call me Ash" in block
    assert "- [rule] Focus 4 hours a day (Mon–Fri)" in block
    assert "Chai" not in block
    assert "Arjun" not in block
    assert "context, not permission" in block


@pytest.mark.asyncio
async def test_build_never_holds_more_than_eight(db, sample_user):
    for index in range(memory_service.EVERYWHERE_LIMIT + 3):
        db.add(_memory(sample_user.id, f"Standing preference {index}", domain="everywhere"))
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert block.count("\n- ") == memory_service.EVERYWHERE_LIMIT


@pytest.mark.asyncio
async def test_build_does_not_change_as_time_passes(db, sample_user):
    db.add(
        _memory(
            sample_user.id,
            "The maid comes Tuesdays and Fridays",
            domain="everywhere",
            schedule={"weekdays": [1, 4], "time": "10:00"},
        )
    )
    await db.flush()

    monday = await build(db, sample_user.id, NOW)
    thursday = await build(db, sample_user.id, datetime(2026, 10, 29, 18, 0, tzinfo=TZ))

    assert monday == thursday
    assert "(Tue, Fri at 10:00)" in monday


@pytest.mark.asyncio
async def test_paused_memory_keeps_using_facts_but_stops_saving(db, sample_user):
    db.add(_memory(sample_user.id, "Call me Ash", domain="everywhere"))
    settings = await get_or_create(db, sample_user.id)
    settings.memory_enabled = False
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert "Call me Ash" in block
    assert PAUSED in block


def test_system_prompt_puts_memory_before_the_clock_and_review_after():
    moment = datetime(2026, 9, 16, 14, 30, tzinfo=TZ)

    prompt = _system_prompt_for(moment, "REVIEW IN PROGRESS", memory_context="WHAT YOU KNOW\n- x")

    assert "current local date and time is Wednesday, September 16, 2026 at 14:30" in prompt
    assert prompt.index("WHAT YOU KNOW") < prompt.index(CLOCK)
    assert prompt.endswith("REVIEW IN PROGRESS")


@pytest.mark.asyncio
async def test_two_turns_share_the_system_prompt_up_to_the_clock(db, sample_user):
    """AC7: no memory change between turns means an identical prefix up to the clock."""
    db.add(_memory(sample_user.id, "Call me Ash", domain="everywhere", kind="preference"))
    db.add(
        _memory(
            sample_user.id,
            "The maid comes Tuesdays",
            domain="everywhere",
            schedule={"weekdays": [1], "time": "10:00"},
        )
    )
    await db.flush()
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]
    _ = [event async for event in stream_turn(db, sample_user.id, "and again", llm)]

    first, second = llm.system_prompts
    assert "Call me Ash" in first.split(CLOCK)[0]
    assert first.split(CLOCK)[0] == second.split(CLOCK)[0]


@pytest.mark.asyncio
async def test_the_prompt_changes_before_the_clock_when_a_memory_does(db, sample_user):
    db.add(_memory(sample_user.id, "Call me Ash", domain="everywhere"))
    await db.flush()
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]
    await memory_service.remember(
        db, sample_user.id, {"text": "I prefer short replies", "domain": "everywhere"}
    )
    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]

    first, second = llm.system_prompts
    assert first.split(CLOCK)[0] != second.split(CLOCK)[0]
    assert "I prefer short replies" in second.split(CLOCK)[0]


@pytest.mark.asyncio
async def test_domain_memories_are_not_in_the_system_prompt(db, sample_user):
    db.add(_memory(sample_user.id, "No meetings before 10", domain="planning", kind="rule"))
    db.add(_memory(sample_user.id, "Passport expires March 2031", domain="looked_up"))
    await db.flush()
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]

    assert "No meetings before 10" not in llm.system_prompts[0]
    assert "Passport" not in llm.system_prompts[0]


def test_memory_policy_only_names_offered_tools():
    """The static policy is part of the prompt the model receives (issue #303)."""
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    assert "memory__remember" in ASSISTANT_SYSTEM_PROMPT
    assert "memory__list" in ASSISTANT_SYSTEM_PROMPT
    assert "memory__update" not in ASSISTANT_SYSTEM_PROMPT
    assert "memory__forget" not in ASSISTANT_SYSTEM_PROMPT
    assert "search for 'update memory' or 'forget memory'" in ASSISTANT_SYSTEM_PROMPT


def test_memory_policy_says_rules_are_context_not_permission():
    """AC14: a conflicting rule is mentioned once; the owner's ask is done."""
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    assert "context, not permission" in ASSISTANT_SYSTEM_PROMPT
    assert "mention it once, then do what they asked" in ASSISTANT_SYSTEM_PROMPT


def test_memory_policy_keeps_recall_language_out_of_write_claims():
    """A recall reply must not trip the unbacked-claim corrector (2026-10-27)."""
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    assert "recall or list facts" in ASSISTANT_SYSTEM_PROMPT
    assert "do not describe them as" in ASSISTANT_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_turn_says_a_private_fact_is_known_and_never_its_value(db, sample_user):
    """#543 AC10/AC11: the per-turn context names saved private facts, not values."""
    from app.domains.memory import private

    await private.set_private(db, sample_user.id, "date_of_birth", None, "1990-04-07")
    pan = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret
    await private.set_private(db, sample_user.id, "pan", None, pan)
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]

    prompt = llm.system_prompts[0]
    assert "- Date of birth: known" in prompt
    assert "- PAN: known" in prompt
    assert "1990" not in prompt.split("PRIVATE DETAILS", 1)[1]
    assert pan not in prompt
    # Private facts are never Everywhere memories.
    assert HEADER not in prompt


@pytest.mark.asyncio
async def test_turn_has_no_private_block_without_private_facts(db, sample_user):
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]

    assert "PRIVATE DETAILS" not in llm.system_prompts[0]


def test_memory_policy_routes_stated_private_details_to_remember():
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    assert "saved privately" in ASSISTANT_SYSTEM_PROMPT
    assert "never repeat" in ASSISTANT_SYSTEM_PROMPT


# --- The attach seam (stub capabilities) ---------------------------------------


class _Lookup(BaseModel):
    query: str = ""


class _AddTicket(BaseModel):
    title: str
    scheduled_time: str | None = None


async def _ok(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    return CapabilityResult(output={"ok": True})


def _stub_registry() -> CapabilityRegistry:
    stubs = [
        Capability(
            name="stub.plan_read",
            description="Read the plan.",
            input_schema=_Lookup,
            permission_scope=PermissionScope.read,
            run=_ok,
            core=True,
            memory_domain="planning",
        ),
        Capability(
            name="stub.spend_read",
            description="Read spending.",
            input_schema=_Lookup,
            permission_scope=PermissionScope.read,
            run=_ok,
            core=True,
            memory_domain="money",
        ),
        Capability(
            name="stub.untagged_read",
            description="Read something else.",
            input_schema=_Lookup,
            permission_scope=PermissionScope.read,
            run=_ok,
            core=True,
        ),
        Capability(
            name="stub.add_ticket",
            description="Add a ticket; Planning only when it schedules a time.",
            input_schema=_AddTicket,
            permission_scope=PermissionScope.read,
            run=_ok,
            core=True,
            memory_domain=lambda params: "planning" if params.scheduled_time else None,
        ),
    ]
    return CapabilityRegistry([*build_default_registry().all(), *stubs])


class _ScriptedLLM:
    """Calls the given tools (one step each), then answers; records every tool result."""

    def __init__(self, calls: list[tuple[str, dict]]):
        self.calls = list(calls)
        self.tool_results: list[tuple[str, dict]] = []
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        last = messages[-1]
        if last.get("role") == "tool":
            self.tool_results.append((last["name"], json.loads(last["content"])))
        if self.calls:
            name, arguments = self.calls.pop(0)
            yield ChatChunk(
                tool_call=ToolCall(id=f"call_{len(self.calls)}", name=name, arguments=arguments)
            )
            return
        yield ChatChunk(text="Here you go.")


async def _seed_domains(db, user_id: str) -> None:
    db.add(_memory(user_id, "No meetings before 10", domain="planning", kind="rule"))
    db.add(_memory(user_id, "Gifts get double budget", domain="money", kind="preference"))
    db.add(_memory(user_id, "Passport expires March 2031", domain="looked_up"))
    await db.flush()


@pytest.mark.asyncio
async def test_a_tagged_read_carries_its_domain_once_per_turn(db, sample_user):
    await _seed_domains(db, sample_user.id)
    llm = _ScriptedLLM([("stub__plan_read", {}), ("stub__plan_read", {"query": "again"})])

    _ = [
        event
        async for event in stream_turn(
            db, sample_user.id, "plan my week", llm, registry=_stub_registry()
        )
    ]

    (_, first), (_, second) = llm.tool_results
    attached = first[MEMORY_CONTEXT_KEY]
    assert attached["domain"] == "planning"
    assert attached["items"] == ["[rule] No meetings before 10"]
    assert "context, not permission" in attached["note"]
    assert "Gifts" not in json.dumps(first)
    assert "Passport" not in json.dumps(first)
    # A second Planning call in the same turn carries nothing again.
    assert MEMORY_CONTEXT_KEY not in second
    # And the rule never reached the system prompt.
    assert all("No meetings before 10" not in prompt for prompt in llm.system_prompts)


@pytest.mark.asyncio
async def test_an_untagged_capability_carries_no_memories(db, sample_user):
    await _seed_domains(db, sample_user.id)
    llm = _ScriptedLLM([("stub__untagged_read", {})])

    _ = [
        event
        async for event in stream_turn(db, sample_user.id, "hi", llm, registry=_stub_registry())
    ]

    ((_, result),) = llm.tool_results
    assert result == {"ok": True}


@pytest.mark.asyncio
async def test_each_domain_loads_once_and_only_its_own_memories(db, sample_user):
    await _seed_domains(db, sample_user.id)
    llm = _ScriptedLLM([("stub__spend_read", {}), ("stub__plan_read", {})])

    _ = [
        event
        async for event in stream_turn(
            db, sample_user.id, "what did I spend?", llm, registry=_stub_registry()
        )
    ]

    (_, money), (_, planning) = llm.tool_results
    assert money[MEMORY_CONTEXT_KEY]["items"] == ["[preference] Gifts get double budget"]
    assert "No meetings" not in json.dumps(money)
    assert planning[MEMORY_CONTEXT_KEY]["items"] == ["[rule] No meetings before 10"]


@pytest.mark.asyncio
async def test_a_resolver_tags_only_the_calls_that_schedule(db, sample_user):
    """AC3's seam: adding a ticket without a time carries no Planning memory."""
    await _seed_domains(db, sample_user.id)
    llm = _ScriptedLLM(
        [
            ("stub__add_ticket", {"title": "Fix the login bug"}),
            ("stub__add_ticket", {"title": "Call Sam", "scheduled_time": "09:00"}),
        ]
    )

    _ = [
        event
        async for event in stream_turn(
            db, sample_user.id, "add a ticket", llm, registry=_stub_registry()
        )
    ]

    (_, unscheduled), (_, scheduled) = llm.tool_results
    assert MEMORY_CONTEXT_KEY not in unscheduled
    assert scheduled[MEMORY_CONTEXT_KEY]["items"] == ["[rule] No meetings before 10"]


@pytest.mark.asyncio
async def test_a_domain_without_memories_attaches_nothing(db, sample_user):
    llm = _ScriptedLLM([("stub__plan_read", {})])

    _ = [
        event
        async for event in stream_turn(db, sample_user.id, "hi", llm, registry=_stub_registry())
    ]

    ((_, result),) = llm.tool_results
    assert result == {"ok": True}


def test_memory_domain_for_resolves_a_string_or_a_function():
    plain = Capability(
        name="x.read",
        description="d",
        input_schema=_AddTicket,
        permission_scope=PermissionScope.read,
        run=_ok,
        memory_domain="food",
    )
    resolved = Capability(
        name="x.write",
        description="d",
        input_schema=_AddTicket,
        permission_scope=PermissionScope.write,
        run=_ok,
        memory_domain=lambda params: "planning" if params.scheduled_time else None,
    )
    untagged = Capability(
        name="x.other",
        description="d",
        input_schema=_AddTicket,
        permission_scope=PermissionScope.read,
        run=_ok,
    )

    assert plain.memory_domain_for(_AddTicket(title="t")) == "food"
    assert resolved.memory_domain_for(_AddTicket(title="t")) is None
    assert resolved.memory_domain_for(_AddTicket(title="t", scheduled_time="09:00")) == "planning"
    assert untagged.memory_domain_for(_AddTicket(title="t")) is None


@pytest.mark.asyncio
async def test_an_attached_scheduled_memory_carries_its_next_date(db, sample_user):
    # The Everywhere block stays clock-free (AC7); a tool result is not cached, so the
    # attached line gives the next occurrence and the model never does date math.
    db.add(
        _memory(
            sample_user.id,
            "The maid comes",
            category="schedule",
            domain="planning",
            schedule={"weekdays": [1, 4], "time": "10:00"},
        )
    )
    await db.flush()
    llm = _ScriptedLLM([("stub__plan_read", {})])

    _ = [
        event
        async for event in stream_turn(
            db, sample_user.id, "remind me when she comes", llm, registry=_stub_registry()
        )
    ]

    ((_, result),) = llm.tool_results
    (line,) = result[MEMORY_CONTEXT_KEY]["items"]
    assert line.startswith("The maid comes (Tue, Fri at 10:00) [next: ")


@pytest.mark.asyncio
async def test_a_failing_memory_lookup_never_breaks_the_turn(db, sample_user, monkeypatch):
    async def _boom(*_args, **_kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr("app.ai.turn_context.domain_memory_context", _boom)
    llm = _ScriptedLLM([("stub__plan_read", {})])

    events = [
        event
        async for event in stream_turn(
            db, sample_user.id, "plan my week", llm, registry=_stub_registry()
        )
    ]

    ((_, result),) = llm.tool_results
    assert result == {"ok": True}
    assert any(getattr(event, "text", None) == "Here you go." for event in events)
