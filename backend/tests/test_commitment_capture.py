"""Tests for the deterministic fallback capture policy (#176)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.commitment_capture import CommitmentCapture, commitment_sentence, parse_due_at
from app.ai.llm import ChatChunk, ToolCall
from app.domains.coaching.models import Commitment
from app.domains.conversation.models import Message

TODAY = date(2026, 10, 19)  # Monday


def test_commitment_sentence_finds_the_first_person_future_claim():
    assert commitment_sentence("I'll run Tuesday and Thursday") == "I'll run Tuesday and Thursday"
    assert commitment_sentence("I will call the dentist tomorrow.") == (
        "I will call the dentist tomorrow."
    )
    assert (
        commitment_sentence("I'm going to start the report today. Then dinner.")
        == "I'm going to start the report today."
    )


def test_commitment_sentence_ignores_questions_wishes_and_third_parties():
    assert commitment_sentence("Will I run Tuesday?") is None
    assert commitment_sentence("I should probably get back into running") is None
    assert commitment_sentence("Maybe I'll run Tuesday") is None
    assert commitment_sentence("She'll run Tuesday") is None
    assert commitment_sentence("Is that a plan?") is None
    assert commitment_sentence("") is None


def test_parse_due_at_uses_the_user_local_today():
    assert parse_due_at("I'll run Tuesday", TODAY) == date(2026, 10, 20)
    assert parse_due_at("I'll run Thursday", TODAY) == date(2026, 10, 22)
    assert parse_due_at("I'll call tomorrow", TODAY) == TODAY + timedelta(days=1)
    assert parse_due_at("I'll call today", TODAY) == TODAY
    assert parse_due_at("I'll run on 2026-11-02", TODAY) == date(2026, 11, 2)
    assert parse_due_at("I'll get back into running", TODAY) is None


@pytest.mark.asyncio
async def test_policy_captures_once_with_message_provenance(db, sample_user):
    policy = CommitmentCapture()
    commitment = await policy.capture_if_needed(
        db,
        sample_user.id,
        message_id="message-7",
        text="I'll run Tuesday and Thursday",
        today=TODAY,
    )

    assert commitment is not None
    assert commitment.source_message_id == "message-7"
    assert commitment.origin == "conversation"
    assert commitment.due_at == date(2026, 10, 20)
    assert commitment.check_back_at == date(2026, 10, 21)
    assert commitment.confidence is None

    again = await policy.capture_if_needed(
        db,
        sample_user.id,
        message_id="message-7",
        text="I'll run Tuesday and Thursday",
        today=TODAY,
    )
    assert again is None


@pytest.mark.asyncio
async def test_policy_skips_when_the_model_already_committed(db, sample_user):
    policy = CommitmentCapture()
    policy.record_explicit_commit()
    captured = await policy.capture_if_needed(
        db,
        sample_user.id,
        message_id="message-1",
        text="I'll run Tuesday and Thursday",
        today=TODAY,
    )
    assert captured is None


@pytest.mark.asyncio
async def test_policy_skips_when_a_plan_hook_already_stored_the_message(db, sample_user):
    # A scheduled task captured through the tasks-capability hook stamps the
    # same message id; the fallback must not add a second row.
    from app.domains.coaching import commitments as commitments_service

    await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="call the dentist",
        origin="task",
        ref_type="task",
        ref_id="task-1",
        due_at=date(2026, 10, 20),
        source_message_id="message-2",
        today=TODAY,
    )
    policy = CommitmentCapture()
    captured = await policy.capture_if_needed(
        db,
        sample_user.id,
        message_id="message-2",
        text="I'll call the dentist tomorrow",
        today=TODAY,
    )
    assert captured is None


class _TextOnlyLLM:
    async def stream_chat(self, messages, system_prompt=None, tools=None):
        yield ChatChunk(text="Noted.")


class _CommitToolLLM:
    """First step calls coaching.commit, second answers in prose."""

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        if not any(message.get("role") == "tool" for message in messages):
            yield ChatChunk(
                tool_call=ToolCall(
                    id="call_1",
                    name="coaching__commit",
                    arguments={"what": "run Tuesday and Thursday"},
                )
            )
        else:
            yield ChatChunk(text="I'll check back on Tuesday.")


async def _user_messages(db, user_id: str) -> list[Message]:
    from sqlalchemy import select

    result = await db.execute(
        select(Message).where(Message.role == "user").order_by(Message.created_at.asc())
    )
    return list(result.scalars().all())


@pytest.mark.asyncio
async def test_stream_turn_captures_a_promise_the_model_did_not_commit(db, sample_user):
    events = [
        event
        async for event in stream_turn(
            db,
            sample_user.id,
            "I'll run Tuesday and Thursday",
            _TextOnlyLLM(),
            build_default_registry(),
        )
    ]
    assert events[-1].type == "done"

    from sqlalchemy import select

    rows = list(
        (await db.execute(select(Commitment).where(Commitment.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    user_messages = await _user_messages(db, sample_user.id)
    assert rows[0].source_message_id == user_messages[0].id
    assert rows[0].what == "I'll run Tuesday and Thursday"


@pytest.mark.asyncio
async def test_stream_turn_does_not_duplicate_an_explicit_commit(db, sample_user):
    events = [
        event
        async for event in stream_turn(
            db,
            sample_user.id,
            "I'll run Tuesday and Thursday",
            _CommitToolLLM(),
            build_default_registry(),
        )
    ]
    assert events[-1].type == "done"

    from sqlalchemy import select

    rows = list(
        (await db.execute(select(Commitment).where(Commitment.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].what == "run Tuesday and Thursday"


@pytest.mark.asyncio
async def test_stream_turn_captures_nothing_for_a_question(db, sample_user):
    async for _ in stream_turn(
        db, sample_user.id, "Will I run Tuesday?", _TextOnlyLLM(), build_default_registry()
    ):
        pass
    from sqlalchemy import select

    rows = await db.execute(select(Commitment).where(Commitment.user_id == sample_user.id))
    assert list(rows.scalars().all()) == []
