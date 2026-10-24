"""The ``coaching.board_context`` read capability (#3, round 3).

One owner-scoped, read-only snapshot of the whiteboard for a coach discussion:
counts, TODAY's cards, SOMEDAY's cards with the coach's reasons, and the Coach
order. No writes, no signal state.
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.core.models import User
from app.domains.coaching.models import CoachingSignalState
from app.domains.conversation.models import Conversation, Message
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task

DAY = date(2026, 10, 24)


def _capability():
    capability = build_default_registry().get("coaching.board_context")
    assert capability is not None
    return capability


async def _run(db, user, **params):
    capability = _capability()
    return await capability.run(
        CapabilityContext(db=db, user_id=user.id, today=DAY),
        capability.input_schema(**params),
    )


async def _task(db, user_id: str, title: str, **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


def test_board_context_is_registered_as_a_read_capability():
    capability = _capability()
    assert capability.permission_scope is PermissionScope.read
    assert capability.hidden is False
    registry = build_default_registry()
    assert registry.resolve_tool("coaching__board_context").name == "coaching.board_context"


async def test_board_context_returns_the_board_shape(db, sample_user):
    today_card = await _task(
        db,
        sample_user.id,
        "Review the migration diff",
        status="scheduled",
        scheduled_date=DAY,
        life_area="work",
        estimated_minutes=40,
    )
    someday_one = await _task(db, sample_user.id, "Reorganise the bookshelf")
    someday_two = await _task(db, sample_user.id, "Plan the trip", life_area="personal")

    result = await _run(db, sample_user)

    output = result.output
    assert output["date"] == DAY.isoformat()
    assert output["counts"] == {"today": 1, "this_week": 0, "someday": 2, "crossed_off": 0}
    assert output["today"] == [
        {
            "reference": f"T-{today_card.reference_number}",
            "title": "Review the migration diff",
            "life_area": "work",
            "estimated_minutes": 40,
            "carried_days": 0,
        }
    ]
    someday_ids = {someday_one.id, someday_two.id}
    assert {entry["title"] for entry in output["someday"]} == {
        "Reorganise the bookshelf",
        "Plan the trip",
    }
    for entry in output["someday"]:
        assert entry["reference"].startswith("T-")
        assert entry["reason"]
    assert [entry["task_id"] for entry in output["coach_order"]] == [
        entry["task_id"] for entry in output["coach_order"]
    ]
    assert {entry["task_id"] for entry in output["coach_order"]} == someday_ids
    for entry in output["coach_order"]:
        assert entry["reference"].startswith("T-")
        assert entry["reason"]


async def test_board_context_marks_carried_cards_and_resolves_another_day(db, sample_user):
    await _task(
        db,
        sample_user.id,
        "Carried card",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=2),
    )
    await _task(db, sample_user.id, "Today card", status="scheduled", scheduled_date=DAY)
    await _task(
        db,
        sample_user.id,
        "Tomorrow card",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=1),
    )

    current = (await _run(db, sample_user)).output
    later = (await _run(db, sample_user, date=(DAY + timedelta(days=1)).isoformat())).output

    current_carried = {card["title"]: card["carried_days"] for card in current["today"]}
    assert current_carried == {"Carried card": 2, "Today card": 0}
    assert current["counts"] == {"today": 2, "this_week": 1, "someday": 0, "crossed_off": 0}

    later_carried = {card["title"]: card["carried_days"] for card in later["today"]}
    assert later["date"] == (DAY + timedelta(days=1)).isoformat()
    assert later_carried == {"Carried card": 3, "Today card": 1, "Tomorrow card": 0}
    assert later["counts"]["this_week"] == 0


async def test_board_context_is_owner_scoped(db, sample_user):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _task(db, other.id, "Not yours", status="scheduled", scheduled_date=DAY)
    mine = await _task(db, sample_user.id, "Mine")

    output = (await _run(db, sample_user)).output

    assert output["counts"]["today"] == 0
    assert [entry["title"] for entry in output["someday"]] == ["Mine"]
    assert all(entry["title"] != "Not yours" for entry in output["someday"])
    assert mine.id in {entry["task_id"] for entry in output["coach_order"]}


async def test_board_context_writes_nothing_and_rejects_a_bad_date(db, sample_user):
    task = await _task(db, sample_user.id, "Snapshot me", estimated_minutes=10)
    before = (task.status, task.scheduled_date, task.deferred_count, task.updated_at)

    await _run(db, sample_user)

    await db.refresh(task)
    assert (task.status, task.scheduled_date, task.deferred_count, task.updated_at) == before
    assert not db.new and not db.dirty
    assert (await db.execute(select(TaskEvent))).scalars().all() == []
    assert (await db.execute(select(CoachingSignalState))).scalars().all() == []
    assert (await db.execute(select(Conversation))).scalars().all() == []
    assert (await db.execute(select(Message))).scalars().all() == []

    with pytest.raises(ValueError):
        await _run(db, sample_user, date="not-a-date")
