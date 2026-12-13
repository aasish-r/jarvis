from datetime import datetime

import pytest
from sqlalchemy import select

from app.ai.feedback_learning_extractor import LessonDraft
from app.domains.memory.models import Memory
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import (
    assert_block_accepts_feedback,
    complete_slot,
    create_session_feedback,
    delete_session_feedback,
    get_session_feedback,
    save_feedback_lesson,
    update_session_feedback,
)


async def _block(db, user, *, status="planned", block_type="focus"):
    block = TimeBlock(
        user_id=user.id,
        title="Deep work",
        block_type=block_type,
        source="manual",
        starts_at=datetime.fromisoformat("2026-07-03T09:00:00"),
        ends_at=datetime.fromisoformat("2026-07-03T10:00:00"),
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


@pytest.mark.asyncio
async def test_complete_slot_sets_status(db, sample_user):
    block = await _block(db, sample_user)
    out = (await complete_slot(db, sample_user.id, block)).slot
    assert out.status == "done"


@pytest.mark.asyncio
async def test_mark_done_rejects_non_planned(db, sample_user):
    block = await _block(db, sample_user, status="done")
    with pytest.raises(ValueError):
        await complete_slot(db, sample_user.id, block)


@pytest.mark.asyncio
async def test_mark_done_rejects_cancelled(db, sample_user):
    block = await _block(db, sample_user, status="cancelled")
    with pytest.raises(ValueError):
        await complete_slot(db, sample_user.id, block)


@pytest.mark.asyncio
async def test_create_feedback_persists_ratings(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        focus_rating=4,
        work_rating=5,
        note="flowed",
    )
    assert feedback.focus_rating == 4
    assert feedback.work_rating == 5
    assert feedback.time_block_id == block.id
    fetched = await get_session_feedback(db, sample_user.id, block.id)
    assert fetched is not None
    assert fetched.id == feedback.id


@pytest.mark.asyncio
async def test_create_feedback_allows_a_note_without_ratings(db, sample_user):
    """The check-in may be skipped to a note alone; ratings are optional."""
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(db, sample_user.id, block, note="no ratings")
    assert feedback.focus_rating is None and feedback.note == "no ratings"


@pytest.mark.asyncio
async def test_create_feedback_updates_block_relationship(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        focus_rating=4,
        work_rating=5,
        note="flowed",
    )
    assert block.feedback is feedback


@pytest.mark.asyncio
async def test_create_feedback_rejects_cancelled_block(db, sample_user):
    block = await _block(db, sample_user, status="cancelled")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(block)


@pytest.mark.asyncio
async def test_create_feedback_accepts_a_planned_focus_block(db, sample_user):
    block = await _block(db, sample_user, status="planned")
    assert_block_accepts_feedback(block)


@pytest.mark.asyncio
async def test_create_feedback_rejects_meeting_block(db, sample_user):
    block = await _block(db, sample_user, status="done", block_type="meeting")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(block)


@pytest.mark.asyncio
async def test_update_feedback_changes_note(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        focus_rating=3,
        work_rating=4,
        note="old",
    )
    updated = await update_session_feedback(
        db,
        block,
        feedback,
        focus_rating=None,
        work_rating=None,
        note="new",
    )
    assert updated.note == "new"
    assert updated.focus_rating == 3


@pytest.mark.asyncio
async def test_delete_feedback_keeps_block_outcome(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db, sample_user.id, block, focus_rating=5, work_rating=5, note=None
    )
    await delete_session_feedback(db, feedback)
    await db.flush()
    assert block.status == "done"
    assert await get_session_feedback(db, sample_user.id, block.id) is None


class _FakeLLM:
    def __init__(self, draft):
        self.draft = draft

    async def complete(self, prompt, response_model=None, system_prompt=None):
        return self.draft


@pytest.mark.asyncio
async def test_feedback_lesson_saves_a_planning_memory_with_the_owners_quote(db, sample_user):
    block = await _block(db, sample_user, status="done")
    note = "I focus better before lunch"
    feedback = await create_session_feedback(
        db, sample_user.id, block, focus_rating=5, work_rating=5, note=note
    )
    draft = LessonDraft(extracted=True, lesson="Focus is better before lunch.")
    memory_id = await save_feedback_lesson(db, sample_user.id, block, feedback, llm=_FakeLLM(draft))
    assert memory_id is not None
    await db.flush()
    memory = (await db.execute(select(Memory).where(Memory.id == memory_id))).scalar_one()
    assert (memory.domain, memory.kind) == ("planning", "lesson")
    assert memory.source_quote == note
    assert (memory.source_ref_type, memory.source_ref_id) == ("session_feedback", feedback.id)
    assert not hasattr(feedback, "learning_id")


@pytest.mark.asyncio
async def test_no_memory_when_the_note_states_no_lesson(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db, sample_user.id, block, focus_rating=4, work_rating=4, note="nothing generalisable"
    )

    class _NoLLM:
        async def complete(self, *args, **kwargs):
            return LessonDraft(extracted=False)

    assert await save_feedback_lesson(db, sample_user.id, block, feedback, llm=_NoLLM()) is None
    assert (await db.execute(select(Memory))).first() is None
