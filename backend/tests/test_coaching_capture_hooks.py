"""Capture and resolver hooks wired into the planner and tasks Capabilities (#176).

Capture is a side effect of planning: a recurring slot series and a scheduled
task are promises. The hooks live in the Capability layer so the `coaching`
domain stays a leaf (I1) — no domain imports coaching.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.planner import (
    CompleteSlotInput,
    CreateSlotInput,
)
from app.ai.capabilities.tasks import (
    CompleteTaskInput,
    CreateTaskInput,
    RescheduleTaskInput,
)
from app.domains.coaching import commitments as commitments_service
from app.domains.coaching.models import Commitment
from app.domains.planner.models import TimeBlock
from app.domains.planner.schemas import RecurrenceInput

TODAY = date(2026, 10, 19)  # Monday


def _ctx(db, user, *, message_id: str = "message-1"):
    return CapabilityContext(db=db, user_id=user.id, today=TODAY, message_id=message_id)


async def _commitments(db, user_id: str) -> list[Commitment]:
    result = await db.execute(select(Commitment).where(Commitment.user_id == user_id))
    return list(result.scalars().all())


@pytest.mark.asyncio
async def test_recurring_slot_series_captures_one_promise(db, sample_user):
    capability = build_default_registry().get("planner.create_slot")
    await capability.run(
        _ctx(db, sample_user),
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 10, 20, 9, 0),
            ends_at=datetime(2026, 10, 20, 10, 0),
            title="Run",
            recurrence=RecurrenceInput(freq="weekly", weekdays=[1, 3]),
        ),
    )

    commitments = await _commitments(db, sample_user.id)
    assert len(commitments) == 1
    commitment = commitments[0]
    assert commitment.origin == "slot"
    assert commitment.ref_type == "series"
    assert commitment.ref_id is not None
    assert commitment.what == "Run"
    assert commitment.due_at == date(2026, 10, 20)
    assert commitment.source_message_id == "message-1"


@pytest.mark.asyncio
async def test_one_off_slot_is_not_a_promise(db, sample_user):
    capability = build_default_registry().get("planner.create_slot")
    await capability.run(
        _ctx(db, sample_user),
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 10, 20, 9, 0),
            ends_at=datetime(2026, 10, 20, 10, 0),
            title="Deep work",
        ),
    )
    assert await _commitments(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_two_captures_for_one_message_store_one_promise(db, sample_user):
    capability = build_default_registry().get("planner.create_slot")
    params = CreateSlotInput(
        block_type="focus",
        starts_at=datetime(2026, 10, 20, 9, 0),
        ends_at=datetime(2026, 10, 20, 10, 0),
        title="Run",
        recurrence=RecurrenceInput(freq="weekly", weekdays=[1]),
    )
    await capability.run(_ctx(db, sample_user, message_id="m1"), params)
    await capability.run(_ctx(db, sample_user, message_id="m1"), params)
    assert len(await _commitments(db, sample_user.id)) == 1


@pytest.mark.asyncio
async def test_scheduled_task_captures_one_promise(db, sample_user):
    capability = build_default_registry().get("tasks.create")
    result = await capability.run(
        _ctx(db, sample_user),
        CreateTaskInput(title="Call the dentist", scheduled_date=date(2026, 10, 20)),
    )

    commitments = await _commitments(db, sample_user.id)
    assert len(commitments) == 1
    commitment = commitments[0]
    assert commitment.origin == "task"
    assert commitment.ref_type == "task"
    assert commitment.ref_id == result.output["task_id"]
    assert commitment.due_at == date(2026, 10, 20)
    assert commitment.check_back_at == date(2026, 10, 21)


@pytest.mark.asyncio
async def test_an_unscheduled_task_is_not_a_promise(db, sample_user):
    capability = build_default_registry().get("tasks.create")
    await capability.run(_ctx(db, sample_user), CreateTaskInput(title="Someday idea"))
    assert await _commitments(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_rescheduling_updates_the_open_promise(db, sample_user):
    registry = build_default_registry()
    created = await registry.get("tasks.create").run(
        _ctx(db, sample_user),
        CreateTaskInput(title="Call the dentist", scheduled_date=date(2026, 10, 20)),
    )
    await registry.get("tasks.reschedule").run(
        _ctx(db, sample_user),
        RescheduleTaskInput(task_id=created.output["task_id"], scheduled_date=date(2026, 10, 23)),
    )

    commitments = await _commitments(db, sample_user.id)
    assert len(commitments) == 1
    assert commitments[0].due_at == date(2026, 10, 23)
    assert commitments[0].check_back_at == date(2026, 10, 24)


@pytest.mark.asyncio
async def test_completing_the_linked_task_keeps_the_promise(db, sample_user):
    registry = build_default_registry()
    created = await registry.get("tasks.create").run(
        _ctx(db, sample_user),
        CreateTaskInput(title="Call the dentist", scheduled_date=date(2026, 10, 20)),
    )
    await registry.get("tasks.complete").run(
        _ctx(db, sample_user), CompleteTaskInput(task_id=created.output["task_id"])
    )

    commitments = await _commitments(db, sample_user.id)
    assert len(commitments) == 1
    assert commitments[0].status == "kept"
    assert commitments[0].reason is None


@pytest.mark.asyncio
async def test_completing_a_linked_slot_keeps_the_promise(db, sample_user):
    block = TimeBlock(
        user_id=sample_user.id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=datetime(2026, 10, 20, 9, 0),
        ends_at=datetime(2026, 10, 20, 10, 0),
        status="planned",
    )
    db.add(block)
    await db.flush()
    commitment = await commitments_service.create_commitment(
        db,
        sample_user.id,
        what="Deep work",
        origin="slot",
        ref_type="slot",
        ref_id=block.id,
        due_at=date(2026, 10, 20),
        today=TODAY,
    )

    capability = build_default_registry().get("planner.complete_slot")
    await capability.run(_ctx(db, sample_user), CompleteSlotInput(block_id=block.id))

    await db.refresh(commitment)
    assert commitment.status == "kept"
