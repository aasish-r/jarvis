from datetime import datetime

import pytest
from sqlalchemy import select

from app.ai.feedback_learning_extractor import LearningDraft
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.planner.models import TimeBlock
from app.domains.planner.service import (
    assert_block_accepts_feedback,
    create_session_feedback,
    delete_session_feedback,
    extract_and_attach_learning,
    get_session_feedback,
    mark_session_done,
    mark_session_missed,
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
async def test_mark_session_done_sets_status(db, sample_user):
    block = await _block(db, sample_user)
    out = await mark_session_done(db, sample_user.id, block)
    assert out.status == "done"


@pytest.mark.asyncio
async def test_mark_session_missed_sets_status(db, sample_user):
    block = await _block(db, sample_user)
    out = await mark_session_missed(db, sample_user.id, block)
    assert out.status == "missed"


@pytest.mark.asyncio
async def test_mark_done_rejects_non_planned(db, sample_user):
    block = await _block(db, sample_user, status="done")
    with pytest.raises(ValueError):
        await mark_session_done(db, sample_user.id, block)


@pytest.mark.asyncio
async def test_mark_missed_rejects_cancelled(db, sample_user):
    block = await _block(db, sample_user, status="cancelled")
    with pytest.raises(ValueError):
        await mark_session_missed(db, sample_user.id, block)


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
    assert feedback.missed_reason is None
    fetched = await get_session_feedback(db, sample_user.id, block.id)
    assert fetched is not None
    assert fetched.id == feedback.id


@pytest.mark.asyncio
async def test_create_missed_feedback_persists_reason(db, sample_user):
    block = await _block(db, sample_user, status="missed")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        missed_reason="avoiding",
        note="could not start",
    )
    assert feedback.missed_reason == "avoiding"
    assert feedback.focus_rating is None
    assert feedback.work_rating is None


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
async def test_create_feedback_rejects_planned_block(db, sample_user):
    block = await _block(db, sample_user, status="planned")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(block)


@pytest.mark.asyncio
async def test_create_feedback_rejects_break_block(db, sample_user):
    block = await _block(db, sample_user, status="done", block_type="break")
    with pytest.raises(ValueError):
        assert_block_accepts_feedback(block)


@pytest.mark.asyncio
async def test_update_feedback_changes_note(db, sample_user):
    block = await _block(db, sample_user, status="missed")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        missed_reason="interrupted",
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
    assert updated.focus_rating is None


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
async def test_extract_attaches_learning_and_evidence(db, sample_user):
    block = await _block(db, sample_user, status="done")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        focus_rating=5,
        work_rating=5,
        note="Email first ruined the flow",
    )
    draft = LearningDraft(
        extracted=True,
        title="Email last",
        lesson="Deep work before email is markedly deeper.",
        trigger_pattern="Opening email at 9",
        reframe="Push email to 11",
        jarvis_reminder=None,
        tags=["focus"],
    )
    learning_id = await extract_and_attach_learning(
        db, sample_user.id, block, feedback, llm=_FakeLLM(draft)
    )
    assert learning_id is not None
    await db.flush()
    assert feedback.learning_id == learning_id
    learned = (
        await db.execute(
            select(Learning).where(
                Learning.id == learning_id,
                Learning.user_id == sample_user.id,
            )
        )
    ).scalar_one()
    assert learned.title == "Email last"
    evidence = (
        await db.execute(
            select(LearningEvidence).where(
                LearningEvidence.learning_id == learned.id,
                LearningEvidence.user_id == sample_user.id,
            )
        )
    ).scalar_one()
    assert evidence.polarity == "followed"
    assert "Email first" in evidence.summary


@pytest.mark.asyncio
async def test_extract_no_learning_when_draft_is_none(db, sample_user):
    block = await _block(db, sample_user, status="missed")
    feedback = await create_session_feedback(
        db,
        sample_user.id,
        block,
        missed_reason="tired",
        note="nothing generalisable here",
    )

    class _NoLLM:
        async def complete(self, *args, **kwargs):
            return LearningDraft(extracted=False, title="", lesson="")

    learning_id = await extract_and_attach_learning(
        db, sample_user.id, block, feedback, llm=_NoLLM()
    )
    assert learning_id is None
    assert feedback.learning_id is None
