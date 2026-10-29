"""The review-in-progress block: the Assistant's view of the open suggestion Pane.

A bell suggestion opens as a Conversation; the seeded assistant message is prose
only (the model never receives ``view_references``), and the user can edit the
staged row on the right. These tests pin the seam that keeps the next turn
grounded: the block appears when a `suggestions.review` Pane is the latest
rendered view, carries the record's *current* editable state, disappears when the
review closes or resolves, and is bounded so it cannot grow the per-step prompt.
"""

import pytest

from app.ai.assistant import stream_turn
from app.ai.llm import ChatChunk
from app.ai.turn_context import (
    REVIEW_HEADER,
    REVIEW_MAX_CHARS,
    build_active_review,
)
from app.domains.conversation.service import append_message, get_or_create_active
from app.domains.suggestions.models import Suggestion


class _CapturingLLM:
    def __init__(self):
        self.system_prompts: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        self.system_prompts.append(system_prompt)
        yield ChatChunk(text="Sure.")


def _review_reference(suggestion_id: str, title: str = "Review suggestion") -> dict:
    return {
        "component_id": "suggestions.review",
        "title": title,
        "params": {
            "suggestion": {
                "id": suggestion_id,
                "type": "task",
                "body_text": "Spend 1 hour on up-skilling",
                "parsed_data": {"priority": 3},
                "goal_id": None,
                "goal_name": None,
                "input_source_id": None,
                "confidence": 0.8,
                "created_at": "2026-10-29T12:00:00",
            }
        },
    }


async def _suggestion(db, user_id: str, **parsed) -> Suggestion:
    suggestion = Suggestion(
        user_id=user_id,
        type="task",
        body_text="Spend 1 hour on up-skilling",
        parsed_data={"title": "Spend 1 hour on up-skilling", "priority": 3, **parsed},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()
    return suggestion


async def _conversation_with_review(db, user_id: str, suggestion_id: str) -> str:
    conversation = await get_or_create_active(db, user_id)
    await append_message(
        db,
        conversation.id,
        "assistant",
        "Let's review this suggestion.",
        view_references=[_review_reference(suggestion_id)],
    )
    await db.flush()
    return conversation.id


@pytest.mark.asyncio
async def test_no_review_open_means_no_block(db, sample_user):
    assert await build_active_review(db, sample_user.id, []) == ""


@pytest.mark.asyncio
async def test_block_names_the_open_suggestion_and_its_current_state(db, sample_user):
    suggestion = await _suggestion(db, sample_user.id, repeat={"freq": "daily"})
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    block = await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))

    assert block.startswith(REVIEW_HEADER)
    assert f"- suggestion id: {suggestion.id}" in block
    assert "- type: task" in block
    assert '"Spend 1 hour on up-skilling"' in block
    assert "priority P3" in block
    assert "repeat Daily" in block
    # The model is told how to reach the non-core tools, not promised they exist.
    assert "assistant__search_tools" in block
    assert "suggestions__" not in block
    assert len(block) <= REVIEW_MAX_CHARS


@pytest.mark.asyncio
async def test_block_is_re_read_from_the_record_not_the_stale_snapshot(db, sample_user):
    """A Pane edit after the seed must reach the very next turn."""
    suggestion = await _suggestion(db, sample_user.id)
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    suggestion.parsed_data = {
        **suggestion.parsed_data,
        "priority": 1,
        "repeat": {"freq": "weekly", "weekdays": [0]},
    }
    await db.flush()
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    block = await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))

    assert "priority P1" in block
    assert "repeat Mon" in block
    assert "priority P3" not in block


@pytest.mark.asyncio
async def test_resolved_review_has_no_block(db, sample_user):
    suggestion = await _suggestion(db, sample_user.id)
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    suggestion.status = "approved"
    await db.flush()
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    assert (
        await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))
        == ""
    )


@pytest.mark.asyncio
async def test_a_text_only_turn_keeps_the_review_open(db, sample_user):
    suggestion = await _suggestion(db, sample_user.id)
    conversation_id = await _conversation_with_review(db, sample_user.id, suggestion.id)
    await append_message(db, conversation_id, "assistant", "Anything else?")
    await db.flush()
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    block = await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))

    assert suggestion.id in block


@pytest.mark.asyncio
async def test_a_newer_view_turn_replaces_the_review(db, sample_user):
    suggestion = await _suggestion(db, sample_user.id)
    conversation_id = await _conversation_with_review(db, sample_user.id, suggestion.id)
    await append_message(
        db,
        conversation_id,
        "assistant",
        "Here are your tasks.",
        view_references=[{"component_id": "tasks.list", "title": "Task list", "params": {}}],
    )
    await db.flush()
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    assert (
        await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))
        == ""
    )


@pytest.mark.asyncio
async def test_block_is_bounded_for_a_long_title(db, sample_user):
    suggestion = Suggestion(
        user_id=sample_user.id,
        type="task",
        body_text="x " * 500,
        parsed_data={"title": "y " * 500, "priority": 2},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    block = await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))

    assert len(block) <= REVIEW_MAX_CHARS


@pytest.mark.asyncio
async def test_turn_prompt_carries_the_open_review_state(db, sample_user):
    suggestion = await _suggestion(db, sample_user.id)
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    suggestion.parsed_data = {
        **suggestion.parsed_data,
        "repeat": {"freq": "daily"},
        "estimated_minutes": 60,
    }
    await db.flush()
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "make it repeat every day", llm)]

    prompt = llm.system_prompts[0]
    assert REVIEW_HEADER in prompt
    assert suggestion.id in prompt
    assert "repeat Daily" in prompt
    assert "estimate ~60m" in prompt


@pytest.mark.asyncio
async def test_turn_prompt_omits_the_review_block_when_none_is_open(db, sample_user):
    llm = _CapturingLLM()

    _ = [event async for event in stream_turn(db, sample_user.id, "hello", llm)]

    assert REVIEW_HEADER not in llm.system_prompts[0]


@pytest.mark.asyncio
async def test_block_uses_the_servers_stamped_repeat_label(db, sample_user):
    """The canonical cadence wording lives on parsed_data.repeat_label; the prompt
    must not re-derive it and drift from the bell."""
    suggestion = await _suggestion(
        db,
        sample_user.id,
        repeat={"cadence": "quota", "period": "week", "target_count": 3, "freq": "weekly"},
        repeat_label="3 times a week",
    )
    await _conversation_with_review(db, sample_user.id, suggestion.id)
    conversation = await get_or_create_active(db, sample_user.id)
    from app.domains.conversation.service import list_messages

    block = await build_active_review(db, sample_user.id, await list_messages(db, conversation.id))

    assert "repeat 3 times a week" in block
