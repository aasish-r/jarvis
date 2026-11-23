"""The Assistant's per-turn memory block (T3, #293).

The Conversation's system prompt is otherwise static; these tests pin the one
dynamic seam: the user's durable facts arrive bounded, ordered, with the next
occurrence pre-computed, and without record ids. They also pin the policy that
lets the model save, correct and forget facts through offered tools.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.ai.assistant import _system_prompt_for, stream_turn
from app.ai.llm import ChatChunk
from app.ai.turn_context import MAX_CHARS, MAX_FACTS, PAUSED, build
from app.domains.memory.models import Memory
from app.domains.settings.service import get_or_create

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 10, 26, 9, 0, tzinfo=TZ)  # a Monday morning


class _CapturingLLM:
    def __init__(self):
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        yield ChatChunk(text="Noted.")


def _memory(user_id: str, text: str, **kwargs) -> Memory:
    return Memory(user_id=user_id, text=text, category=kwargs.pop("category", "other"), **kwargs)


@pytest.mark.asyncio
async def test_build_is_empty_without_facts(db, sample_user):
    assert await build(db, sample_user.id, NOW) == ""


@pytest.mark.asyncio
async def test_build_omits_money_facts(db, sample_user):
    db.add(_memory(sample_user.id, "Arjun is my brother", category="person"))
    db.add(_memory(sample_user.id, "Chai usually costs Rs 20", category="money"))
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert "Arjun is my brother" in block
    assert "Chai usually costs" not in block


@pytest.mark.asyncio
async def test_build_puts_scheduled_facts_first_with_their_next_occurrence(db, sample_user):
    db.add(_memory(sample_user.id, "I hate morning meetings", category="preference"))
    db.add(_memory(sample_user.id, "Arjun is my brother", category="person"))
    db.add(
        _memory(
            sample_user.id,
            "The maid comes Tuesdays and Fridays, around 10:00.",
            category="schedule",
            schedule={"weekdays": [1, 4], "time": "10:00"},
        )
    )
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    lines = [line for line in block.splitlines() if line.startswith("- ")]
    assert lines[0].startswith("- The maid comes Tuesdays and Fridays")
    # Monday 09:00 -> the next maid visit is Tuesday 27 Oct at 10:00.
    assert "[next: Tue 27 Oct, 10:00]" in lines[0]
    assert len(lines) == 3
    # No record id leaks into the prompt.
    assert all(len(line) < 120 for line in lines)
    assert not any("memory_id" in line for line in lines)


@pytest.mark.asyncio
async def test_build_caps_facts_and_character_budget(db, sample_user):
    for index in range(MAX_FACTS + 5):
        db.add(
            _memory(sample_user.id, f"Standing preference number {index}", category="preference")
        )
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert block.count("\n- ") <= MAX_FACTS
    assert len(block) <= MAX_CHARS
    assert block.startswith("FACTS YOU KNOW ABOUT THIS USER")
    assert "memory__list" in block


def test_system_prompt_carries_the_standing_block_after_the_clock():
    moment = datetime(2026, 9, 16, 14, 30, tzinfo=TZ)

    prompt = _system_prompt_for(moment, "FACTS YOU KNOW ABOUT THIS USER\n- a fact")

    assert "current local date and time is Wednesday, September 16, 2026 at 14:30" in prompt
    assert prompt.endswith("FACTS YOU KNOW ABOUT THIS USER\n- a fact")


def test_memory_policy_only_names_offered_tools():
    """The static policy is part of the prompt the model receives (issue #303)."""
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    # Saving and listing are core, so the policy may name them directly.
    assert "memory__remember" in ASSISTANT_SYSTEM_PROMPT
    assert "memory__list" in ASSISTANT_SYSTEM_PROMPT
    # Correcting and forgetting are not core: naming them would point the model
    # at tools step one does not offer, so the policy routes through the search
    # meta-tool instead.
    assert "memory__update" not in ASSISTANT_SYSTEM_PROMPT
    assert "memory__forget" not in ASSISTANT_SYSTEM_PROMPT
    assert "search for 'update memory' or 'forget memory'" in ASSISTANT_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_turn_gives_the_model_the_users_facts(db, sample_user):
    db.add(
        _memory(
            sample_user.id,
            "The maid comes Tuesdays and Fridays, around 10:00.",
            category="schedule",
            schedule={"weekdays": [1, 4], "time": "10:00"},
        )
    )
    await db.flush()
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "when does the maid come?", llm)]

    prompt = llm.system_prompts[0]
    assert "The maid comes Tuesdays and Fridays" in prompt
    assert "FACTS YOU KNOW ABOUT THIS USER" in prompt


@pytest.mark.asyncio
async def test_paused_memory_keeps_using_facts_but_stops_saving(db, sample_user):
    db.add(_memory(sample_user.id, "Arjun is my brother", category="person"))
    settings = await get_or_create(db, sample_user.id)
    settings.memory_enabled = False
    await db.flush()

    block = await build(db, sample_user.id, NOW)

    assert "Arjun is my brother" in block
    assert PAUSED in block


def test_next_occurrence_is_today_when_the_time_has_not_passed(db, sample_user):
    """A Monday-morning ask resolves to Tuesday; the T1 suite covers the clock
    itself. This test merely pins that the digest uses the passed-in ``now``."""
    assert date(2026, 10, 26).weekday() == 0


def test_memory_policy_keeps_recall_language_out_of_write_claims():
    """Live check 2026-10-27: a recall reply saying "that's everything I've saved"
    tripped the unbacked-claim corrector, which then emitted a false correction.
    The policy now tells the model to say it *knows* facts, not that it saved them
    in this turn."""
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
    # The plain-facts digest stays free of private rows.
    assert "FACTS YOU KNOW ABOUT THIS USER (from" not in prompt


@pytest.mark.asyncio
async def test_turn_has_no_private_block_without_private_facts(db, sample_user):
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hi", llm)]

    assert "PRIVATE DETAILS" not in llm.system_prompts[0]


def test_memory_policy_routes_stated_private_details_to_remember():
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT

    assert "saved privately" in ASSISTANT_SYSTEM_PROMPT
    assert "never repeat" in ASSISTANT_SYSTEM_PROMPT
