"""The board's single write (#220): gestures, rank placement, undo, effects.

These tests drive ``tasks.board_update`` through its registered Capability — the
same path ``/actions/invoke`` runs — and assert the domain effect plus the undo
payload. Rank placement is asserted through the real board read, so the write
and the read cannot drift.
"""

from datetime import date, datetime, time, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.task_board import BoardUpdateInput
from app.core.effects import begin_effects, drain_effects
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task
from app.domains.tasks.whiteboard import read_whiteboard

# A user-local Friday; every write is driven by the context's explicit day so
# the tests never depend on when they run.
DAY = date(2026, 10, 23)


def _capability():
    capability = build_default_registry().get("tasks.board_update")
    assert capability is not None
    return capability


@pytest.fixture
def context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id, today=DAY)


async def _update(context, **params):
    return await _capability().run(context, BoardUpdateInput(**params))


async def _apply_undo(context, result):
    undo = build_default_registry().get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(context, params)


async def _task(context, title: str = "Card", **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=context.user_id, title=title, **defaults)
    context.db.add(task)
    await context.db.flush()
    return task


async def _zone_ids(context, zone: str) -> list[str]:
    board = await read_whiteboard(context.db, context.user_id, day=context.today)
    return [card.task_id for card in getattr(board.zones, zone)]


async def _events(db, task_id: str) -> list[TaskEvent]:
    result = await db.execute(
        select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.created_at)
    )
    return list(result.scalars().all())


def test_board_update_is_a_write_capability():
    capability = _capability()

    assert capability.permission_scope is PermissionScope.write
    assert capability.name == "tasks.board_update"


def test_board_update_input_accepts_exactly_one_gesture():
    assert BoardUpdateInput(task_id="t", gesture="place", zone="today")
    assert BoardUpdateInput(task_id="t", gesture="place", zone="this_week", on_date="2026-10-25")
    assert BoardUpdateInput(task_id="t", gesture="color", color=None)
    assert BoardUpdateInput(task_id="t", gesture="restore")

    invalid = [
        {"task_id": "t", "gesture": "place"},
        {"task_id": "t", "gesture": "place", "zone": "today", "color": "sage"},
        {"task_id": "t", "gesture": "place", "zone": "today", "on_date": "2026-10-25"},
        {"task_id": "t", "gesture": "place", "zone": "crossed_off"},
        {"task_id": "t", "gesture": "color"},
        {"task_id": "t", "gesture": "color", "zone": "today", "color": "sage"},
        {"task_id": "t", "gesture": "color", "color": "red"},
        {"task_id": "t", "gesture": "restore", "zone": "someday"},
        {"task_id": "t", "gesture": "restore", "after_task_id": "other"},
        {"task_id": "t", "gesture": "restore", "color": "sage"},
    ]
    for payload in invalid:
        with pytest.raises(ValidationError):
            BoardUpdateInput(**payload)


async def test_place_today_schedules_for_the_context_day(context):
    task = await _task(context)
    begin_effects()

    result = await _update(context, task_id=task.id, gesture="place", zone="today")

    await context.db.refresh(task)
    assert task.scheduled_date == DAY
    assert task.scheduled_time is None
    assert task.status == "scheduled"
    assert task.board_rank == 1024
    assert "tasks" in drain_effects()

    assert result.output["task_id"] == task.id
    assert result.undo.capability == "tasks.restore"
    assert result.undo.params["task_id"] == task.id
    assert result.undo.params["status"] == "confirmed"
    assert result.undo.params["scheduled_date"] is None
    assert result.undo.params["board_rank"] is None
    assert [event.to_status for event in await _events(context.db, task.id)] == ["scheduled"]
    assert task.id in await _zone_ids(context, "today")


async def test_reordering_a_carried_card_inside_today_keeps_its_carried_day(context):
    """A drop inside TODAY is rank-only: no silent re-dating, so the mark survives."""
    carried_date = DAY - timedelta(days=2)
    carried = await _task(
        context,
        status="scheduled",
        scheduled_date=carried_date,
        scheduled_time=time(9, 0),
        board_rank=1024,
    )
    other = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=2048)
    assert await _zone_ids(context, "today") == [carried.id, other.id]

    await _update(
        context,
        task_id=carried.id,
        gesture="place",
        zone="today",
        after_task_id=other.id,
    )

    await context.db.refresh(carried)
    assert carried.scheduled_date == carried_date
    assert carried.scheduled_time == time(9, 0)
    assert carried.status == "scheduled"
    assert carried.board_rank == 3072
    assert await _zone_ids(context, "today") == [other.id, carried.id]

    board = await read_whiteboard(context.db, context.user_id, day=context.today)
    card = next(card for card in board.zones.today if card.task_id == carried.id)
    assert card.carried_days == 2


async def test_place_this_week_schedules_the_default_slot_tomorrow(context):
    task = await _task(context)

    await _update(context, task_id=task.id, gesture="place", zone="this_week")

    await context.db.refresh(task)
    assert task.scheduled_date == DAY + timedelta(days=1)
    assert task.scheduled_time is None
    assert task.status == "scheduled"
    assert task.board_rank == 1024
    assert task.id in await _zone_ids(context, "this_week")


async def test_place_this_week_on_a_named_day_schedules_that_day(context):
    task = await _task(context)

    await _update(
        context,
        task_id=task.id,
        gesture="place",
        zone="this_week",
        on_date=DAY + timedelta(days=3),
    )

    await context.db.refresh(task)
    assert task.scheduled_date == DAY + timedelta(days=3)
    assert task.scheduled_time is None
    assert task.status == "scheduled"
    assert task.id in await _zone_ids(context, "this_week")


async def test_place_rejects_a_named_day_outside_the_board_week(context):
    for on_date in (DAY, DAY - timedelta(days=1), DAY + timedelta(days=8)):
        task = await _task(context)
        with pytest.raises(ValueError):
            await _update(
                context,
                task_id=task.id,
                gesture="place",
                zone="this_week",
                on_date=on_date,
            )
        await context.db.refresh(task)
        assert task.scheduled_date is None
        assert task.status == "confirmed"


async def test_place_rejects_a_named_day_for_another_zone(context):
    task = await _task(context)

    with pytest.raises(ValueError):
        await _update(
            context,
            task_id=task.id,
            gesture="place",
            zone="today",
            on_date=DAY,
        )

    await context.db.refresh(task)
    assert task.scheduled_date is None


async def test_undo_restores_a_named_day_placement(context):
    task = await _task(
        context,
        status="scheduled",
        scheduled_date=DAY - timedelta(days=2),
        scheduled_time=time(9, 0),
        board_rank=2048,
    )

    result = await _update(
        context,
        task_id=task.id,
        gesture="place",
        zone="this_week",
        on_date=DAY + timedelta(days=4),
    )
    await _apply_undo(context, result)

    await context.db.refresh(task)
    assert task.scheduled_date == DAY - timedelta(days=2)
    assert task.scheduled_time == time(9, 0)
    assert task.board_rank == 2048
    assert task.status == "scheduled"


async def test_place_someday_clears_the_day_without_bumping_deferred_count(context):
    task = await _task(
        context,
        status="scheduled",
        scheduled_date=DAY - timedelta(days=2),
        scheduled_time=time(9, 0),
        deferred_count=3,
        board_rank=2048,
    )

    result = await _update(context, task_id=task.id, gesture="place", zone="someday")

    await context.db.refresh(task)
    assert task.scheduled_date is None
    assert task.scheduled_time is None
    assert task.status == "confirmed"
    assert task.deferred_count == 3  # the board's unschedule is not a defer
    assert task.board_rank == 2048  # D4: a card keeps its rank when it moves zone
    assert task.id in await _zone_ids(context, "someday")
    assert task.id not in await _zone_ids(context, "today")
    assert result.undo.params["status"] == "scheduled"
    assert result.undo.params["scheduled_date"] == (DAY - timedelta(days=2)).isoformat()
    assert result.undo.params["scheduled_time"] == "09:00:00"
    assert "deferred_count" not in result.undo.params


async def test_place_between_neighbours_writes_the_midpoint(context):
    above = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1024)
    below = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=3072)
    moving = await _task(context, title="Moving")

    await _update(
        context,
        task_id=moving.id,
        gesture="place",
        zone="today",
        after_task_id=above.id,
        before_task_id=below.id,
    )

    await context.db.refresh(moving)
    assert moving.board_rank == 2048
    assert await _zone_ids(context, "today") == [above.id, moving.id, below.id]


async def test_place_without_neighbours_appends_after_the_largest_rank(context):
    first = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1024)
    second = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=2048)
    moving = await _task(context, title="Moving")

    await _update(context, task_id=moving.id, gesture="place", zone="today")

    await context.db.refresh(moving)
    assert moving.board_rank == 3072
    assert await _zone_ids(context, "today") == [first.id, second.id, moving.id]


async def test_place_rebalances_when_the_rank_gap_collapses(context):
    above = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1024)
    below = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1025)
    moving = await _task(context, title="Moving")

    await _update(
        context,
        task_id=moving.id,
        gesture="place",
        zone="today",
        after_task_id=above.id,
        before_task_id=below.id,
    )

    await context.db.refresh(above)
    await context.db.refresh(below)
    await context.db.refresh(moving)
    assert above.board_rank == 1024
    assert below.board_rank == 2048
    assert moving.board_rank == 1536
    assert await _zone_ids(context, "today") == [above.id, moving.id, below.id]


async def test_place_ranks_unranked_cards_before_inserting_between_them(context):
    above = await _task(
        context,
        status="scheduled",
        scheduled_date=DAY,
        created_at=datetime(2026, 10, 1, 9, 0, 0),
    )
    below = await _task(
        context,
        status="scheduled",
        scheduled_date=DAY,
        created_at=datetime(2026, 10, 2, 9, 0, 0),
    )
    moving = await _task(context, title="Moving")

    await _update(
        context,
        task_id=moving.id,
        gesture="place",
        zone="today",
        after_task_id=above.id,
        before_task_id=below.id,
    )

    await context.db.refresh(above)
    await context.db.refresh(below)
    await context.db.refresh(moving)
    assert above.board_rank == 1024
    assert below.board_rank == 2048
    assert moving.board_rank == 1536
    assert await _zone_ids(context, "today") == [above.id, moving.id, below.id]


async def test_place_rejects_cross_zone_neighbours_without_a_partial_write(context):
    neighbour = await _task(
        context, status="scheduled", scheduled_date=DAY + timedelta(days=2)
    )  # this week, not today
    moving = await _task(context)

    with pytest.raises(ValueError):
        await _update(
            context,
            task_id=moving.id,
            gesture="place",
            zone="today",
            after_task_id=neighbour.id,
        )

    await context.db.refresh(moving)
    assert moving.status == "confirmed"
    assert moving.scheduled_date is None
    assert moving.board_rank is None


async def test_place_rejects_inconsistent_neighbour_order(context):
    above = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=2048)
    below = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1024)
    moving = await _task(context)

    with pytest.raises(ValueError):
        await _update(
            context,
            task_id=moving.id,
            gesture="place",
            zone="today",
            after_task_id=above.id,
            before_task_id=below.id,
        )

    await context.db.refresh(moving)
    assert moving.scheduled_date is None


async def test_place_rejects_a_foreign_task_and_foreign_neighbours(context, db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = Task(user_id=other.id, title="Not yours", status="confirmed")
    db.add(foreign)
    await db.flush()
    mine = await _task(context)

    with pytest.raises(LookupError):
        await _update(context, task_id=foreign.id, gesture="place", zone="today")
    with pytest.raises(LookupError):
        await _update(
            context,
            task_id=mine.id,
            gesture="place",
            zone="today",
            after_task_id=foreign.id,
        )

    await db.refresh(mine)
    assert mine.scheduled_date is None


async def test_place_rejects_a_crossed_off_card(context):
    task = await _task(context, status="done", completed_at=datetime(2026, 10, 23, 10, 0, 0))

    with pytest.raises(ValueError):
        await _update(context, task_id=task.id, gesture="place", zone="today")

    await context.db.refresh(task)
    assert task.status == "done"
    assert task.scheduled_date is None


async def test_place_keeps_the_fields_the_board_does_not_own(context):
    task = await _task(context, title="Keep me", priority=4, sort_rank=2048, life_area="work")

    await _update(context, task_id=task.id, gesture="place", zone="today")

    await context.db.refresh(task)
    assert task.title == "Keep me"
    assert task.priority == 4
    assert task.sort_rank == 2048
    assert task.life_area == "work"


async def test_color_sets_and_clears_the_tint(context):
    task = await _task(context, status="scheduled", scheduled_date=DAY)
    begin_effects()

    first = await _update(context, task_id=task.id, gesture="color", color="sage")

    await context.db.refresh(task)
    assert task.note_color == "sage"
    assert task.status == "scheduled"
    assert task.scheduled_date == DAY
    assert "tasks" in drain_effects()
    assert first.undo.capability == "tasks.restore"
    assert first.undo.params == {"task_id": task.id, "note_color": None}

    cleared = await _update(context, task_id=task.id, gesture="color", color=None)

    await context.db.refresh(task)
    assert task.note_color is None
    assert cleared.undo.params["note_color"] == "sage"


async def test_restore_uncompletes_with_the_ordinary_obligations(context):
    completed_at = datetime(2026, 10, 23, 10, 15, 0)
    task = await _task(
        context,
        status="done",
        completed_at=completed_at,
        scheduled_date=DAY - timedelta(days=1),
    )
    begin_effects()

    result = await _update(context, task_id=task.id, gesture="restore")

    await context.db.refresh(task)
    assert task.status == "scheduled"  # it still has a scheduled date
    assert task.completed_at is None
    assert task.scheduled_date == DAY - timedelta(days=1)
    assert "tasks" in drain_effects()
    assert [
        (event.from_status, event.to_status) for event in await _events(context.db, task.id)
    ] == [("done", "scheduled")]
    assert result.undo.params["status"] == "done"
    assert result.undo.params["completed_at"] == "2026-10-23T10:15:00"

    await _apply_undo(context, result)

    await context.db.refresh(task)
    assert task.status == "done"
    assert task.completed_at == completed_at


async def test_restore_unscheduled_card_returns_it_to_the_backlog(context):
    task = await _task(context, status="done", completed_at=datetime(2026, 10, 23, 10, 0, 0))

    await _update(context, task_id=task.id, gesture="restore")

    await context.db.refresh(task)
    assert task.status == "confirmed"
    assert task.completed_at is None
    assert task.id in await _zone_ids(context, "someday")


async def test_restore_rejects_a_card_that_is_not_crossed_off(context):
    task = await _task(context)

    with pytest.raises(ValueError):
        await _update(context, task_id=task.id, gesture="restore")

    await context.db.refresh(task)
    assert task.status == "confirmed"


async def test_undo_restores_the_previous_zone_rank_and_status(context):
    task = await _task(
        context,
        status="scheduled",
        scheduled_date=DAY - timedelta(days=4),
        board_rank=2048,
    )

    result = await _update(context, task_id=task.id, gesture="place", zone="today")

    await _apply_undo(context, result)

    await context.db.refresh(task)
    assert task.status == "scheduled"
    assert task.scheduled_date == DAY - timedelta(days=4)
    assert task.board_rank == 2048
    assert task.id in await _zone_ids(context, "today")  # carried, not lost


async def test_a_far_future_card_can_be_pulled_into_today(context):
    far = await _task(
        context, title="Far", status="scheduled", scheduled_date=DAY + timedelta(days=40)
    )
    first = await _task(context, status="scheduled", scheduled_date=DAY, board_rank=1024)

    await _update(context, task_id=far.id, gesture="place", zone="today", after_task_id=first.id)

    assert await _zone_ids(context, "today") == [first.id, far.id]
