"""Scoped memory through the capabilities, one full turn at a time (#552 T2).

Each test drives ``stream_turn`` with a fake LLM that captures everything the model
is sent (system prompt and messages on every step), so what an AC claims about the
model input is read off that input, not off a helper.
"""

import json

import pytest
from sqlalchemy import select

from app.ai.assistant import stream_turn
from app.ai.llm import ChatChunk, ToolCall
from app.domains.memory.models import Memory
from app.domains.tasks.models import Task

RULE = "No meetings before 10"
MONEY = "Happy paying double for good shoes"
PASSPORT = "Passport expires 14 March 2031"


class _CapturingLLM:
    """Plays one scripted step per model call and records each call's input."""

    def __init__(self, *steps: list[ChatChunk]):
        self.steps = list(steps)
        self.system_prompts: list[str] = []
        self.inputs: list[str] = []
        self.messages: list[list[dict]] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt or "")
        self.inputs.append(json.dumps(messages, default=str))
        self.messages.append(list(messages))
        for chunk in self.steps.pop(0):
            yield chunk

    def tool_output(self, step: int) -> dict:
        """The last tool result the model saw on ``step``, parsed."""
        tool = [m for m in self.messages[step] if m.get("role") == "tool"][-1]
        return json.loads(tool["content"])

    @property
    def everything(self) -> str:
        return "\n".join([*self.system_prompts, *self.inputs])


def _call(name: str, **arguments) -> list[ChatChunk]:
    return [ChatChunk(tool_call=ToolCall(id="call_1", name=name, arguments=arguments))]


def _say(text: str = "Done.") -> list[ChatChunk]:
    return [ChatChunk(text=text)]


async def _seed(db, user_id: str, text: str, domain: str, **extra) -> Memory:
    memory = Memory(user_id=user_id, text=text, category="other", domain=domain, **extra)
    db.add(memory)
    await db.flush()
    return memory


async def _turn(db, user_id: str, message: str, llm: _CapturingLLM) -> list:
    return [event async for event in stream_turn(db, user_id, message, llm)]


@pytest.mark.asyncio
async def test_a_planner_read_carries_the_planning_rule_and_the_prompt_does_not(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    llm = _CapturingLLM(_call("planner__show_day"), _say("Here is your week."))

    await _turn(db, sample_user.id, "plan my week", llm)

    assert RULE not in llm.system_prompts[0]
    assert RULE not in llm.inputs[0]
    assert RULE in llm.inputs[1], "the planner read's result carries the Planning rule"


@pytest.mark.asyncio
async def test_adding_a_ticket_with_no_time_carries_no_planning_memory(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    llm = _CapturingLLM(_call("tasks__create", title="Fix the login ticket"), _say())

    await _turn(db, sample_user.id, "add a ticket: fix the login bug", llm)

    assert RULE not in llm.everything
    assert (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()


@pytest.mark.asyncio
async def test_a_finance_read_carries_money_memories_once_and_no_planning_ones(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    await _seed(db, sample_user.id, MONEY, "money")
    llm = _CapturingLLM(_call("finance__summary"), _say("You spent nothing."))

    await _turn(db, sample_user.id, "how much did I spend this month?", llm)

    assert RULE not in llm.everything
    assert llm.inputs[1].count(MONEY) == 1, "a money memory reaches the model once"
    assert MONEY not in llm.system_prompts[0]


@pytest.mark.asyncio
async def test_the_attached_header_says_context_not_permission(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    llm = _CapturingLLM(_call("planner__show_day"), _say())

    await _turn(db, sample_user.id, "what's on today?", llm)

    attached = llm.inputs[1]
    assert "context, not permission" in attached
    assert "mention it once" in attached


@pytest.mark.asyncio
async def test_a_nine_oclock_meeting_under_a_rule_is_booked_with_the_rule_in_front(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    llm = _CapturingLLM(
        _call(
            "tasks__create",
            title="Meeting with Sam",
            scheduled_date="2031-01-06",
            scheduled_time="09:00",
        ),
        _say("Booked 9:00. Note you prefer no meetings before 10."),
    )

    await _turn(db, sample_user.id, "book a meeting with Sam tomorrow at 9:00", llm)

    assert RULE in llm.inputs[1], "scheduling a time carries the Planning rule"
    task = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().one()
    assert task.scheduled_time.hour == 9, "the rule is context: the meeting is booked as asked"


@pytest.mark.asyncio
async def test_a_looked_up_memory_reaches_the_model_only_when_searched(db, sample_user):
    await _seed(db, sample_user.id, PASSPORT, "looked_up")
    unrelated = _CapturingLLM(_call("planner__show_day"), _say())
    await _turn(db, sample_user.id, "what's on today?", unrelated)
    assert PASSPORT not in unrelated.everything

    llm = _CapturingLLM(_call("memory__search", query="passport expiry"), _say("14 March 2031."))
    await _turn(db, sample_user.id, "when does my passport expire?", llm)

    assert PASSPORT not in llm.inputs[0]
    assert PASSPORT in llm.inputs[1]


@pytest.mark.asyncio
async def test_remember_saves_a_rule_under_planning_and_says_so(db, sample_user):
    llm = _CapturingLLM(
        _call(
            "memory__remember",
            text="No meetings before 10",
            domain="planning",
            kind="rule",
            quote="I don't take meetings before 10",
        ),
        _say("Saved under Planning."),
    )

    await _turn(db, sample_user.id, "I don't take meetings before 10", llm)

    memory = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalar_one()
    assert (memory.domain, memory.kind) == ("planning", "rule")
    assert memory.source_quote == "I don't take meetings before 10"
    assert llm.tool_output(1)["saved_under"] == "Planning"


@pytest.mark.asyncio
async def test_a_quote_not_in_the_message_is_replaced_by_the_owners_own_words(db, sample_user):
    llm = _CapturingLLM(
        _call(
            "memory__remember",
            text="Prefers aisle seats",
            domain="looked_up",
            quote="the email said she likes aisle seats",
        ),
        _say(),
    )

    await _turn(db, sample_user.id, "I like aisle seats on flights", llm)

    memory = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalar_one()
    assert memory.source_quote == "I like aisle seats on flights"


@pytest.mark.asyncio
async def test_a_ninth_everywhere_memory_asks_which_one_moves(db, sample_user):
    for index in range(8):
        await _seed(db, sample_user.id, f"Everywhere fact {index}", "everywhere")
    llm = _CapturingLLM(
        _call(
            "memory__remember", text="Always reply briefly", domain="everywhere", kind="preference"
        ),
        _say("Which one should move?"),
    )

    await _turn(db, sample_user.id, "always reply briefly", llm)

    result = llm.tool_output(1)
    assert result["saved"] is False
    assert "which one" in result["reason"]
    assert len(result["everywhere"]) == 8
    rows = (
        (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalars().all()
    )
    assert len(rows) == 8
    # The per-turn prompt never holds more than eight.
    assert llm.system_prompts[0].count("Everywhere fact") == 8


@pytest.mark.asyncio
async def test_update_moves_a_memory_to_another_domain(db, sample_user):
    memory = await _seed(db, sample_user.id, "Likes tea", "everywhere")
    llm = _CapturingLLM(_call("memory__update", memory_id=memory.id, domain="food"), _say())

    await _turn(db, sample_user.id, "that's a food thing", llm)

    await db.refresh(memory)
    assert memory.domain == "food"


@pytest.mark.asyncio
async def test_list_groups_by_domain_with_a_used_when_line(db, sample_user):
    await _seed(db, sample_user.id, RULE, "planning", kind="rule")
    await _seed(db, sample_user.id, PASSPORT, "looked_up")
    llm = _CapturingLLM(_call("memory__list"), _say())

    await _turn(db, sample_user.id, "what do you know about me?", llm)

    groups = llm.tool_output(1)["groups"]
    assert [g["key"] for g in groups] == ["planning", "looked_up"]
    assert all(g["used_when"] for g in groups)


@pytest.mark.asyncio
async def test_a_fallback_quote_never_keeps_an_identifier_in_plain_text(db, sample_user):
    llm = _CapturingLLM(
        _call("memory__remember", text="Prefers morning meetings", domain="planning"),
        _say(),
    )

    pan = "ABCDE1234F"  # a made-up PAN  # pragma: allowlist secret
    await _turn(db, sample_user.id, f"My PAN is {pan}, and I prefer morning meetings", llm)

    memory = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalar_one()
    assert pan not in memory.source_quote
    assert memory.source_quote == "My PAN is •••, and I prefer morning meetings"


@pytest.mark.asyncio
async def test_a_rule_saved_without_a_domain_goes_under_planning(db, sample_user):
    llm = _CapturingLLM(
        _call("memory__remember", text="No meetings before 10", kind="rule"), _say()
    )

    await _turn(db, sample_user.id, "No meetings before 10, please", llm)

    memory = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalar_one()
    assert (memory.domain, memory.kind) == ("planning", "rule")
    assert llm.tool_output(1)["saved_under"] == "Planning"


@pytest.mark.asyncio
async def test_a_fact_said_earlier_and_saved_now_keeps_the_earlier_words(db, sample_user):
    # Staging (#552 Verify): saved during "Plan my week.", the rule kept that message
    # as its quote. The owner's earlier words in the conversation are the quote.
    await _turn(
        db, sample_user.id, "I don't take meetings before 10", _CapturingLLM(_say("Noted."))
    )
    llm = _CapturingLLM(
        _call(
            "memory__remember",
            text="No meetings before 10",
            domain="planning",
            kind="rule",
            quote="I don't take meetings before 10",
        ),
        _say(),
    )

    await _turn(db, sample_user.id, "Plan my week.", llm)

    memory = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).scalar_one()
    assert memory.source_quote == "I don't take meetings before 10"


def test_the_remember_schema_tells_a_rule_from_a_preference():
    from app.ai.capabilities.memory import RememberMemoryInput

    kind = RememberMemoryInput.model_json_schema()["properties"]["kind"]["description"]
    assert "no meetings before 10" in kind
    assert "preference: a like" in kind
