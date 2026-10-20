"""Tests for the commitment object, capture dedupe and the resolver rule (#176)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.effects import current_effects, drain_effects
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment
from app.domains.coaching.reasons import (
    CommitmentReason,
    CommitmentStatus,
    commitment_reason_from_legacy,
    validate_reason,
)
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task

TODAY = date(2026, 10, 19)  # Monday
DUE = date(2026, 10, 20)  # Tuesday


async def _rows(db, user_id: str) -> list[Commitment]:
    result = await db.execute(select(Commitment).where(Commitment.user_id == user_id))
    return list(result.scalars().all())


async def _one(db, user_id: str) -> Commitment:
    rows = await _rows(db, user_id)
    assert len(rows) == 1
    return rows[0]


async def _task(db, user_id: str, *, status: str = "scheduled") -> Task:
    task = Task(user_id=user_id, title="Call the dentist", status=status)
    db.add(task)
    await db.flush()
    return task


async def _slot(db, user_id: str, *, status: str = "planned") -> TimeBlock:
    block = TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=datetime(2026, 10, 20, 9, 0),
        ends_at=datetime(2026, 10, 20, 10, 0),
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


async def test_check_back_defaults_to_the_day_after_due(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice this week", due_at=DUE, today=TODAY
    )
    assert commitment.due_at == DUE
    assert commitment.check_back_at == DUE + timedelta(days=1)
    assert commitment.status == "open"
    assert commitment.origin == "conversation"


async def test_check_back_defaults_to_tomorrow_without_a_due_date(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db, sample_user.id, what="get back into running", today=TODAY
    )
    assert commitment.due_at is None
    assert commitment.check_back_at == TODAY + timedelta(days=1)


async def test_explicit_check_back_wins(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="run tuesday, ask thursday",
        due_at=DUE,
        check_back_at=DUE + timedelta(days=2),
        today=TODAY,
    )
    assert commitment.check_back_at == DUE + timedelta(days=2)


async def test_capture_validates_its_fields(db, sample_user):
    with pytest.raises(ValueError, match="what"):
        await commitments_service.create_commitment(db, sample_user.id, what="  ", today=TODAY)
    with pytest.raises(ValueError, match="ref_type and ref_id"):
        await commitments_service.create_commitment(
            db, sample_user.id, what="x", ref_type="task", today=TODAY
        )
    with pytest.raises(ValueError, match="ref_type"):
        await commitments_service.create_commitment(
            db, sample_user.id, what="x", ref_type="behavior", ref_id="b1", today=TODAY
        )
    with pytest.raises(ValueError, match="origin"):
        await commitments_service.create_commitment(
            db, sample_user.id, what="x", origin="form", today=TODAY
        )
    with pytest.raises(ValueError, match="confidence"):
        await commitments_service.create_commitment(
            db, sample_user.id, what="x", confidence=9, today=TODAY
        )


async def test_same_source_message_is_stored_once(db, sample_user):
    first = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="I'll run Tuesday and Thursday",
        due_at=DUE,
        source_message_id="message-1",
        today=TODAY,
    )
    second = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="I'll run Tuesday and Thursday",
        due_at=DUE,
        source_message_id="message-1",
        today=TODAY,
    )
    assert first.id == second.id
    assert len(await _rows(db, sample_user.id)) == 1


async def test_open_ref_is_one_promise_and_reschedules_update_it(db, sample_user):
    task = await _task(db, sample_user.id)
    first = await commitments_service.capture_from_task(
        db, sample_user.id, task_id=task.id, what="Call the dentist", due_at=DUE
    )
    assert first.origin == "task" and first.ref_type == "task" and first.ref_id == task.id

    moved = await commitments_service.capture_from_task(
        db,
        sample_user.id,
        task_id=task.id,
        what="Call the dentist",
        due_at=DUE + timedelta(days=2),
    )
    assert moved.id == first.id
    assert moved.due_at == DUE + timedelta(days=2)
    assert moved.check_back_at == DUE + timedelta(days=3)
    assert len(await _rows(db, sample_user.id)) == 1


async def test_a_resolved_ref_can_be_promised_again(db, sample_user):
    task = await _task(db, sample_user.id)
    first = await commitments_service.capture_from_task(
        db, sample_user.id, task_id=task.id, what="Call the dentist", due_at=DUE
    )
    await commitments_service.resolve_commitment(
        db,
        sample_user.id,
        first.id,
        status=CommitmentStatus.dropped,
        reason=CommitmentReason.no_cue,
    )
    second = await commitments_service.capture_from_task(
        db, sample_user.id, task_id=task.id, what="Call the dentist", due_at=DUE
    )
    assert second.id != first.id
    assert len(await _rows(db, sample_user.id)) == 2


async def test_resolve_requires_the_reason_matrix(db, sample_user):
    commitment = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice", today=TODAY
    )
    with pytest.raises(ValueError, match="reason"):
        await commitments_service.resolve_commitment(
            db, sample_user.id, commitment.id, status=CommitmentStatus.dropped
        )
    with pytest.raises(ValueError, match="no reason"):
        await commitments_service.resolve_commitment(
            db,
            sample_user.id,
            commitment.id,
            status=CommitmentStatus.kept,
            reason=CommitmentReason.capacity,
        )
    with pytest.raises(ValueError, match="kept, moved or dropped"):
        await commitments_service.resolve_commitment(
            db, sample_user.id, commitment.id, status=CommitmentStatus.open
        )
    with pytest.raises(ValueError, match="Unknown commitment reason"):
        await commitments_service.resolve_commitment(
            db, sample_user.id, commitment.id, status=CommitmentStatus.moved, reason="too-ambitious"
        )

    resolved = await commitments_service.resolve_commitment(
        db, sample_user.id, commitment.id, status=CommitmentStatus.kept
    )
    assert resolved.status == "kept"
    assert resolved.reason is None

    with pytest.raises(ValueError, match="already resolved"):
        await commitments_service.resolve_commitment(
            db,
            sample_user.id,
            commitment.id,
            status=CommitmentStatus.dropped,
            reason=CommitmentReason.capacity,
        )


async def test_resolve_unknown_id_is_an_error(db, sample_user):
    with pytest.raises(ValueError, match="not found"):
        await commitments_service.resolve_commitment(
            db, sample_user.id, "missing", status=CommitmentStatus.kept
        )


async def test_replaced_stores_the_replacement(db, sample_user):
    first = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice", today=TODAY
    )
    second = await commitments_service.create_commitment(
        db, sample_user.id, what="walk twice", today=TODAY
    )
    resolved = await commitments_service.resolve_commitment(
        db,
        sample_user.id,
        first.id,
        status=CommitmentStatus.dropped,
        reason=CommitmentReason.replaced,
        replaced_by=second.id,
    )
    assert resolved.reason == "replaced"
    assert resolved.replaced_by == second.id


async def test_resolve_from_ref_keeps_linked_task_and_slot_promises(db, sample_user):
    task = await _task(db, sample_user.id)
    slot = await _slot(db, sample_user.id)
    task_commitment = await commitments_service.capture_from_task(
        db, sample_user.id, task_id=task.id, what="Call the dentist", due_at=DUE
    )
    slot_commitment = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Deep work",
        origin="slot",
        ref_type="slot",
        ref_id=slot.id,
        due_at=DUE,
        today=TODAY,
    )

    kept_tasks = await commitments_service.resolve_from_ref(
        db, sample_user.id, ref_type="task", ref_id=task.id
    )
    kept_slots = await commitments_service.resolve_from_ref(
        db, sample_user.id, ref_type="slot", ref_id=slot.id
    )

    assert [row.id for row in kept_tasks] == [task_commitment.id]
    assert [row.id for row in kept_slots] == [slot_commitment.id]
    assert task_commitment.status == "kept"
    assert slot_commitment.status == "kept"
    assert task_commitment.reason is None


async def test_due_commitments_never_raise_a_resolved_ref(db, sample_user):
    done_task = await _task(db, sample_user.id, status="done")
    await commitments_service.capture_from_task(
        db, sample_user.id, task_id=done_task.id, what="Done task", due_at=TODAY - timedelta(days=1)
    )
    # This one has no ref and is due; it must still be raised.
    due = await commitments_service.create_commitment(
        db, sample_user.id, what="run twice", due_at=TODAY - timedelta(days=1), today=TODAY
    )
    # This one is not due yet.
    await commitments_service.create_commitment(
        db, sample_user.id, what="future", due_at=TODAY + timedelta(days=5), today=TODAY
    )

    due_rows = await commitments_service.due_commitments(db, sample_user.id, TODAY)

    assert [row.id for row in due_rows] == [due.id]


async def test_capture_declares_the_coaching_effect(db, sample_user):
    drain_effects()
    await commitments_service.create_commitment(db, sample_user.id, what="run twice", today=TODAY)
    assert "coaching" in current_effects()


def test_legacy_missed_reasons_map_at_the_boundary():
    assert commitment_reason_from_legacy("tired") is CommitmentReason.capacity
    assert commitment_reason_from_legacy("interrupted") is CommitmentReason.context_changed
    assert commitment_reason_from_legacy("avoiding") is CommitmentReason.avoidance
    assert commitment_reason_from_legacy("unclear_what_to_do") is CommitmentReason.unclear
    # Decided on #178: legacy rows never captured a replacement.
    assert (
        commitment_reason_from_legacy("chose_something_else") is CommitmentReason.no_longer_matters
    )
    assert commitment_reason_from_legacy("unknown") is None
    assert commitment_reason_from_legacy(None) is None


def test_reason_vocabulary_is_the_closed_eight():
    assert {reason.value for reason in CommitmentReason} == {
        "no-cue",
        "capacity",
        "too-hard",
        "unclear",
        "avoidance",
        "no-longer-matters",
        "context-changed",
        "replaced",
    }
    with pytest.raises(ValueError, match="Unknown commitment reason"):
        validate_reason(CommitmentStatus.dropped, "too-ambitious")
    with pytest.raises(ValueError, match="required"):
        validate_reason(CommitmentStatus.moved, None)
    validate_reason(CommitmentStatus.kept, None)
