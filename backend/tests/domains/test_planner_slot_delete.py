"""Deleting a planner slot (ADR-0064): the slot should never have existed.

Cancel stays the record that a slot did not happen (a drop the coach counts).
Delete removes it from every surface, for any status, undoes with
``POST /slots/{id}/restore``, never comes back through series materialization,
cancels its reminders, wakes the phone for a running session and leaves linked
tasks alone. These tests pin that at the HTTP route, the service and the reads
other domains make.
"""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.time import today as user_today
from app.domains.coaching.day_items import list_day_items
from app.domains.mental.reality_overlay import load_focus_facts
from app.domains.notifications import dispatch
from app.domains.notifications.models import Notification, NotificationChannel
from app.domains.planner import service as planner
from app.domains.planner.models import DELETED_STATUS, SlotSeries, TimeBlock
from app.domains.planner.recurrence import ensure_series_materialized
from app.domains.tasks.models import Task

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "deleter@example.com", "password": _TEST_PASSWORD, "name": "D"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def _utc(db, user_id: str) -> None:
    from app.core.models import User

    user = await db.get(User, user_id)
    user.timezone = "UTC"
    await db.flush()


async def _block(db, user_id: str, *, status: str, starts_at: datetime, minutes: int = 30):
    block = TimeBlock(
        user_id=user_id,
        title="Focus session",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=starts_at,
        ends_at=None if status == "in_progress" else starts_at + timedelta(minutes=minutes),
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


async def _pending_kinds(db, block_id: str) -> set[str]:
    rows = await db.execute(
        select(Notification.kind).where(
            Notification.ref_id == block_id, Notification.status == "pending"
        )
    )
    return set(rows.scalars().all())


async def _phone(db, user_id: str) -> None:
    db.add(NotificationChannel(user_id=user_id, kind="fcm", token="fcm-token"))
    await db.flush()


async def _focus_window_sends(db) -> list[str]:
    """Dispatch what is due; return the block ids the phone was woken for."""
    with (
        patch.object(dispatch.fcm, "send", AsyncMock()) as fcm_send,
        patch.object(dispatch.web_push, "send", AsyncMock()),
    ):
        await dispatch.dispatch_due(db)
    return [
        call.kwargs["ref_id"]
        for call in fcm_send.await_args_list
        if call.kwargs["kind"] == "focus_window"
    ]


# ---- HTTP contract ----


@pytest.mark.parametrize("status", ["planned", "done", "cancelled"])
async def test_delete_route_removes_a_one_off_slot_of_any_status(client, db, auth, status):
    headers, user_id = auth
    await _utc(db, user_id)
    day = await user_today(db, user_id)
    block = await _block(
        db, user_id, status=status, starts_at=datetime.combine(day, datetime.min.time())
    )

    res = await client.delete(f"/api/planner/slots/{block.id}", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True}
    assert await planner.get_slot(db, user_id, block.id) is None
    plan = (await client.get(f"/api/planner/day?date={day}", headers=headers)).json()
    assert block.id not in {slot["id"] for slot in plan["scheduled_blocks"]}
    # A second delete finds nothing: the slot is gone.
    again = await client.delete(f"/api/planner/slots/{block.id}", headers=headers)
    assert again.status_code == 404


async def test_restore_route_brings_the_slot_back_with_its_status(client, db, auth):
    headers, user_id = auth
    await _utc(db, user_id)
    starts = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=3)
    block = await _block(db, user_id, status="done", starts_at=starts)

    await client.delete(f"/api/planner/slots/{block.id}", headers=headers)
    res = await client.post(f"/api/planner/slots/{block.id}/restore", headers=headers)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["id"] == block.id
    assert body["status"] == "done"
    assert (await planner.get_slot(db, user_id, block.id)).status_before_delete is None
    # Restoring a live slot (or an unknown one) is 404: only a deleted slot comes back.
    again = await client.post(f"/api/planner/slots/{block.id}/restore", headers=headers)
    assert again.status_code == 404
    unknown = await client.post("/api/planner/slots/nope/restore", headers=headers)
    assert unknown.status_code == 404


async def test_delete_and_restore_are_owner_scoped(client, db, auth, sample_user):
    headers, _ = auth
    foreign = await _block(
        db, sample_user.id, status="planned", starts_at=datetime.now(UTC) + timedelta(hours=1)
    )

    assert (
        await client.delete(f"/api/planner/slots/{foreign.id}", headers=headers)
    ).status_code == 404
    await planner.delete_slot(db, sample_user.id, foreign)
    assert (
        await client.post(f"/api/planner/slots/{foreign.id}/restore", headers=headers)
    ).status_code == 404


async def test_series_scope_on_a_one_off_slot_is_409_and_writes_nothing(client, db, auth):
    headers, user_id = auth
    block = await _block(
        db, user_id, status="planned", starts_at=datetime.now(UTC) + timedelta(hours=1)
    )

    res = await client.delete(f"/api/planner/slots/{block.id}?scope=following", headers=headers)

    assert res.status_code == 409
    assert (await planner.get_slot(db, user_id, block.id)).status == "planned"


async def test_delete_route_records_an_owner_act_for_a_focus_session(client, db, auth):
    from app.domains.conversation.models import Message
    from app.domains.conversation.service import get_or_create_active

    headers, user_id = auth
    await _utc(db, user_id)
    conversation = await get_or_create_active(db, user_id)
    block = await _block(
        db,
        user_id,
        status="done",
        starts_at=datetime.now(UTC).replace(hour=11, minute=1, second=0, microsecond=0)
        - timedelta(days=1),
        minutes=18,
    )

    await client.delete(f"/api/planner/slots/{block.id}", headers=headers)

    acts = (
        (
            await db.execute(
                select(Message.content).where(
                    Message.conversation_id == conversation.id, Message.role == "owner_act"
                )
            )
        )
        .scalars()
        .all()
    )
    assert any("I deleted the focus session (11:01–11:19)" in act for act in acts)


# ---- Running session, reminders, tasks ----


async def test_deleting_the_running_session_frees_the_slot_and_wakes_the_phone(db, sample_user):
    await _phone(db, sample_user.id)
    block, _ = await planner.start_focus_session(db, sample_user.id)
    assert await _focus_window_sends(db) == [block.id]

    await planner.delete_slot(db, sample_user.id, block)

    assert await planner.get_running_focus(db, sample_user.id) is None
    assert await _focus_window_sends(db) == [block.id]
    # The one-running invariant holds: a new session can start at once.
    fresh, created = await planner.start_focus_session(db, sample_user.id)
    assert created and fresh.id != block.id


async def test_restoring_a_deleted_running_session_runs_again_unless_another_runs(db, sample_user):
    block, _ = await planner.start_focus_session(db, sample_user.id)
    await planner.delete_slot(db, sample_user.id, block)
    other, _ = await planner.start_focus_session(db, sample_user.id)

    deleted = await planner.get_deleted_slot(db, sample_user.id, block.id)
    with pytest.raises(ValueError, match="Another focus session is running"):
        await planner.restore_deleted_slot(db, sample_user.id, deleted)
    assert (await planner.get_deleted_slot(db, sample_user.id, block.id)) is not None

    await planner.delete_slot(db, sample_user.id, other)
    restored = await planner.restore_deleted_slot(db, sample_user.id, deleted)
    assert restored.status == "in_progress"
    assert (await planner.get_running_focus(db, sample_user.id)).id == block.id


async def test_delete_cancels_reminders_and_restore_reschedules_them(db, sample_user):
    block = await planner.create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": datetime.now(UTC) + timedelta(hours=2),
            "ends_at": datetime.now(UTC) + timedelta(hours=3),
            "life_area": "work",
            "source": "manual",
        },
    )
    assert await _pending_kinds(db, block.id) == {"slot_lead", "slot_start", "focus_checkin"}

    await planner.delete_slot(db, sample_user.id, block)
    assert await _pending_kinds(db, block.id) == set()

    deleted = await planner.get_deleted_slot(db, sample_user.id, block.id)
    await planner.restore_deleted_slot(db, sample_user.id, deleted)
    assert await _pending_kinds(db, block.id) == {"slot_lead", "slot_start", "focus_checkin"}


async def test_delete_keeps_linked_tasks_and_restore_brings_the_links_back(db, sample_user):
    task = Task(user_id=sample_user.id, title="Write intro", status="confirmed")
    db.add(task)
    await db.flush()
    starts = datetime.now(UTC) + timedelta(days=1)
    block = await planner.create_slot(
        db,
        sample_user.id,
        {
            "block_type": "focus",
            "starts_at": starts,
            "ends_at": starts + timedelta(hours=1),
            "task_ids": [task.id],
            "source": "manual",
        },
    )
    await db.refresh(task)
    scheduled = task.scheduled_date

    await planner.delete_slot(db, sample_user.id, block)

    await db.refresh(task)
    assert task.deleted_at is None
    assert task.scheduled_date == scheduled
    deleted = await planner.get_deleted_slot(db, sample_user.id, block.id)
    restored = await planner.restore_deleted_slot(db, sample_user.id, deleted)
    assert [linked.id for linked in restored.tasks] == [task.id]


# ---- Every surface ----


async def test_a_deleted_session_leaves_every_read(db, sample_user):
    await _utc(db, sample_user.id)
    day = await user_today(db, sample_user.id)
    starts = datetime.combine(day, datetime.min.time(), tzinfo=UTC) + timedelta(hours=1)
    kept = await _block(db, sample_user.id, status="done", starts_at=starts)
    gone = await _block(db, sample_user.id, status="done", starts_at=starts + timedelta(hours=1))
    dropped = await _block(
        db, sample_user.id, status="cancelled", starts_at=starts + timedelta(hours=2)
    )
    await planner.create_session_feedback(db, sample_user.id, gone, focus_rating=2)

    await planner.delete_slot(db, sample_user.id, gone)
    await planner.delete_slot(db, sample_user.id, dropped)

    # The day grid (web and phone share this read) and the coach's day loop.
    assert [block.id for block in await planner.list_slots_for_day(db, sample_user.id, day)] == [
        kept.id
    ]
    items = await list_day_items(db, sample_user.id, day)
    assert [item.ref_id for item in items if item.ref_type == "time_block"] == [kept.id]
    # Focus trends / the Focus page: a deleted block is not a block at all.
    facts = await load_focus_facts(db, sample_user.id, day, day)
    assert [block.id for block in facts.blocks] == [kept.id]
    # Its check-in goes with it.
    assert await planner.get_session_feedback(db, sample_user.id, gone.id) is None
    # Momentum: deleting the only done block of a day empties that day.
    await planner.delete_slot(db, sample_user.id, kept)
    momentum = await planner.momentum(db, sample_user.id, day)
    assert momentum.days[-1].showed_up is False


async def test_a_deleted_slot_is_absent_from_the_phone_today(client, db, sample_user):
    import bcrypt

    from app.domains.wellbeing.models import WellbeingDevice

    await _utc(db, sample_user.id)
    device = WellbeingDevice(
        user_id=sample_user.id,
        name="Phone",
        token_hash=bcrypt.hashpw(b"s3cret", bcrypt.gensalt()).decode(),
    )
    db.add(device)
    await db.flush()
    day = await user_today(db, sample_user.id)
    block = await _block(
        db,
        sample_user.id,
        status="planned",
        starts_at=datetime.combine(day, datetime.min.time(), tzinfo=UTC) + timedelta(hours=23),
    )
    headers = {"Authorization": f"Bearer {device.id}.s3cret"}
    before = (await client.get("/api/planner/device/today", headers=headers)).json()
    assert [slot["id"] for slot in before] == [block.id]

    await planner.delete_slot(db, sample_user.id, block)

    after = (await client.get("/api/planner/device/today", headers=headers)).json()
    assert after == []


# ---- Series ----


async def _daily_series(db, user_id: str, first: date) -> SlotSeries:
    start = datetime.combine(first, datetime.min.time(), tzinfo=UTC) + timedelta(hours=9)
    block = await planner.create_slot(
        db,
        user_id,
        {
            "block_type": "focus",
            "starts_at": start,
            "ends_at": start + timedelta(hours=1),
            "title": "Standup",
            "recurrence": {"freq": "daily", "interval": 1},
        },
    )
    await ensure_series_materialized(db, user_id, first + timedelta(days=6))
    return await db.get(SlotSeries, block.series_id)


async def _on(db, user_id: str, day: date) -> list[TimeBlock]:
    return await planner.list_slots_for_day(db, user_id, day)


async def test_deleting_one_occurrence_never_rematerializes_it(db, sample_user):
    await _utc(db, sample_user.id)
    first = (await user_today(db, sample_user.id)) + timedelta(days=1)
    series = await _daily_series(db, sample_user.id, first)
    victim_day = first + timedelta(days=2)
    (victim,) = await _on(db, sample_user.id, victim_day)

    await planner.delete_slot(db, sample_user.id, victim)

    assert await _on(db, sample_user.id, victim_day) == []
    # Rewinding the watermark makes the materializer revisit the day; it stays empty.
    series.materialized_through = None
    await db.flush()
    await ensure_series_materialized(db, sample_user.id, first + timedelta(days=6))
    assert await _on(db, sample_user.id, victim_day) == []
    assert len(await _on(db, sample_user.id, victim_day + timedelta(days=1))) == 1
    # Undo puts the very same row back in the series.
    deleted = await planner.get_deleted_slot(db, sample_user.id, victim.id)
    await planner.restore_deleted_slot(db, sample_user.id, deleted)
    (back,) = await _on(db, sample_user.id, victim_day)
    assert back.id == victim.id and back.series_id == series.id


async def test_a_deleted_day_stays_deleted_when_the_series_time_changes(db, sample_user):
    await _utc(db, sample_user.id)
    first = (await user_today(db, sample_user.id)) + timedelta(days=1)
    await _daily_series(db, sample_user.id, first)
    victim_day = first + timedelta(days=2)
    (victim,) = await _on(db, sample_user.id, victim_day)
    await planner.delete_slot(db, sample_user.id, victim)
    (anchor,) = await _on(db, sample_user.id, first)
    later = datetime.combine(first, datetime.min.time(), tzinfo=UTC) + timedelta(hours=10)

    await planner.update_slot(
        db,
        sample_user.id,
        anchor,
        {"starts_at": later, "ends_at": later + timedelta(hours=1), "scope": "all"},
    )
    await ensure_series_materialized(db, sample_user.id, first + timedelta(days=6))

    assert await _on(db, sample_user.id, victim_day) == []
    (moved,) = await _on(db, sample_user.id, victim_day + timedelta(days=1))
    assert moved.starts_at.hour == 10


async def test_a_deleted_day_stays_deleted_after_a_following_split(db, sample_user):
    await _utc(db, sample_user.id)
    first = (await user_today(db, sample_user.id)) + timedelta(days=1)
    await _daily_series(db, sample_user.id, first)
    victim_day = first + timedelta(days=3)
    (victim,) = await _on(db, sample_user.id, victim_day)
    await planner.delete_slot(db, sample_user.id, victim)
    (split_at,) = await _on(db, sample_user.id, first + timedelta(days=1))
    later = datetime.combine(split_at.starts_at.date(), datetime.min.time(), tzinfo=UTC)

    await planner.update_slot(
        db,
        sample_user.id,
        split_at,
        {
            "starts_at": later + timedelta(hours=11),
            "ends_at": later + timedelta(hours=12),
            "scope": "following",
        },
    )
    await ensure_series_materialized(db, sample_user.id, first + timedelta(days=6))

    assert await _on(db, sample_user.id, victim_day) == []
    assert len(await _on(db, sample_user.id, victim_day + timedelta(days=1))) == 1


async def test_delete_following_removes_the_occurrence_and_ends_the_series(db, sample_user):
    await _utc(db, sample_user.id)
    first = (await user_today(db, sample_user.id)) + timedelta(days=1)
    series = await _daily_series(db, sample_user.id, first)
    cut_day = first + timedelta(days=2)
    (cut,) = await _on(db, sample_user.id, cut_day)
    await planner.complete_slot(db, sample_user.id, cut)

    await planner.delete_slot(db, sample_user.id, cut, scope="following")

    await db.refresh(series)
    assert series.end_date == cut_day - timedelta(days=1)
    assert await _on(db, sample_user.id, cut_day) == []
    assert await _on(db, sample_user.id, cut_day + timedelta(days=1)) == []
    assert len(await _on(db, sample_user.id, first)) == 1
    # Not a drop: the occurrence is deleted, not cancelled.
    assert (await db.get(TimeBlock, cut.id)).status == DELETED_STATUS


async def test_delete_all_removes_the_series_and_the_occurrence(db, sample_user):
    await _utc(db, sample_user.id)
    first = (await user_today(db, sample_user.id)) + timedelta(days=1)
    series = await _daily_series(db, sample_user.id, first)
    (target,) = await _on(db, sample_user.id, first + timedelta(days=1))

    await planner.delete_slot(db, sample_user.id, target, scope="all")

    assert await db.get(SlotSeries, series.id) is None
    for offset in range(7):
        assert await _on(db, sample_user.id, first + timedelta(days=offset)) == []


async def test_cancel_route_with_a_series_scope_still_records_the_drop(client, db, auth):
    headers, user_id = auth
    await _utc(db, user_id)
    first = (await user_today(db, user_id)) + timedelta(days=1)
    series = await _daily_series(db, user_id, first)
    (target,) = await _on(db, user_id, first + timedelta(days=1))

    res = await client.post(
        f"/api/planner/slots/{target.id}/cancel",
        headers=headers,
        json={"reason": "Moving to async", "scope": "following"},
    )

    assert res.status_code == 200, res.text
    assert res.json()["status"] == "cancelled"
    await db.refresh(series)
    assert series.end_date == first
