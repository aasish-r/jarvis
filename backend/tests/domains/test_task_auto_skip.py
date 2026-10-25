"""T4 (#247): the "Missed" rule — an unmarked recurring occurrence is closed by
the system two full days after its scheduled day, with recorded provenance that
keeps it distinct from a user's own skip.

The Monday-to-Wednesday boundary is simulated by freezing the read-clock seam
(``auto_skip.today_helper``) — never by sleeping. Rows are seeded directly with
fixed scheduled dates; every completion assertion goes through the ordinary REST
task lifecycle.
"""

from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core.effects import begin_effects, current_effects
from app.core.time import to_naive_utc
from app.core.time import today as today_helper
from app.domains.notifications.models import Notification
from app.domains.tasks import auto_skip as auto_skip_module
from app.domains.tasks.auto_skip import GRACE_DAYS, auto_skip_missed_occurrences
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.whiteboard import read_whiteboard

AUTO_SKIP_REASON = "not marked within 2 days"


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "auto-skip@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def _series(
    db,
    user_id: str,
    *,
    start_date: date | None = None,
    watermark: date | None = None,
    title: str = "Work out",
) -> TaskSeries:
    if start_date is None:
        start_date = await today_helper(db, user_id)
    series = TaskSeries(
        user_id=user_id,
        title=title,
        priority=3,
        life_area="personal",
        source="manual",
        freq="daily",
        interval=1,
        start_date=start_date,
        materialized_through=watermark,
    )
    db.add(series)
    await db.flush()
    return series


async def _occurrence(
    db,
    series: TaskSeries,
    day: date,
    *,
    status: str = "scheduled",
    deleted_at: datetime | None = None,
    scheduled_time: time | None = None,
) -> Task:
    task = Task(
        user_id=series.user_id,
        title=series.title,
        status=status,
        scheduled_date=day,
        scheduled_time=scheduled_time,
        series_id=series.id,
        deleted_at=deleted_at,
    )
    db.add(task)
    await db.flush()
    return task


def _freeze_today(monkeypatch, value: date) -> None:
    """Freeze the auto-skip pass's user-local "today" (the Clock seam)."""
    monkeypatch.setattr(auto_skip_module, "today_helper", AsyncMock(return_value=value))


async def _events(db, task_id: str):
    from app.domains.tasks.events_service import list_events_for_task

    return await list_events_for_task(db, task_id)


# --- The grace boundary: Monday open Mon/Tue, Missed Wednesday ---------------


async def test_monday_occurrence_is_open_monday_and_tuesday_and_missed_on_wednesday(
    db, sample_user, monkeypatch
):
    monday = date(2026, 10, 19)  # a real Monday
    series = await _series(db, sample_user.id, start_date=monday, watermark=monday)
    occurrence = await _occurrence(db, series, monday)

    for day in (monday, monday + timedelta(days=1)):
        _freeze_today(monkeypatch, day)
        assert await auto_skip_missed_occurrences(db, sample_user.id) == 0
        await db.refresh(occurrence)
        assert occurrence.status == "scheduled"
        assert occurrence.auto_skipped_at is None

    instant = datetime(2026, 10, 21, 0, 7, tzinfo=UTC)
    _freeze_today(monkeypatch, monday + timedelta(days=GRACE_DAYS))
    assert await auto_skip_missed_occurrences(db, sample_user.id, now=instant) == 1

    await db.refresh(occurrence)
    assert occurrence.status == "skipped"
    assert occurrence.missed is True
    assert occurrence.auto_skipped_at == to_naive_utc(instant)

    events = await _events(db, occurrence.id)
    assert len(events) == 1
    assert events[0].from_status == "scheduled"
    assert events[0].to_status == "skipped"
    assert events[0].reason == AUTO_SKIP_REASON
    assert events[0].metadata_json == {"auto_skipped": True}


async def test_auto_skip_cancels_the_occurrences_pending_reminder(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    series = await _series(db, sample_user.id)
    occurrence = await _occurrence(
        db,
        series,
        today_d - timedelta(days=GRACE_DAYS + 1),
        scheduled_time=time(7, 0),
    )
    reminder = Notification(
        user_id=sample_user.id,
        kind="task_reminder",
        payload={},
        send_at=datetime.now(UTC),
        ref_id=occurrence.id,
    )
    db.add(reminder)
    await db.flush()

    assert await auto_skip_missed_occurrences(db, sample_user.id) == 1

    await db.refresh(reminder)
    assert reminder.status == "cancelled"


# --- Effects and idempotency -------------------------------------------------


async def test_effect_is_declared_only_when_asked_and_something_changed(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    series = await _series(db, sample_user.id)
    await _occurrence(db, series, today_d - timedelta(days=GRACE_DAYS + 1))

    # The read-path default declares nothing even though a row changed.
    begin_effects()
    assert await auto_skip_missed_occurrences(db, sample_user.id) == 1
    assert current_effects() == []

    # Idempotent: a repeated pass changes nothing and declares nothing.
    begin_effects()
    assert await auto_skip_missed_occurrences(db, sample_user.id, emit_effect=True) == 0
    assert current_effects() == []

    # A fresh eligible row declares the tasks effect when emission is asked for.
    await _occurrence(db, series, today_d - timedelta(days=GRACE_DAYS))
    begin_effects()
    assert await auto_skip_missed_occurrences(db, sample_user.id, emit_effect=True) == 1
    assert current_effects() == ["tasks"]


# --- Who is eligible ---------------------------------------------------------


async def test_one_off_tasks_are_never_auto_skipped(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    one_off = Task(
        user_id=sample_user.id,
        title="Buy milk",
        status="scheduled",
        scheduled_date=today_d - timedelta(days=30),
    )
    db.add(one_off)
    await db.flush()

    assert await auto_skip_missed_occurrences(db, sample_user.id) == 0

    await db.refresh(one_off)
    assert one_off.status == "scheduled"
    assert one_off.auto_skipped_at is None


async def test_resolved_and_deleted_occurrences_are_untouched(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    old = today_d - timedelta(days=GRACE_DAYS + 5)
    series = await _series(db, sample_user.id)
    done = await _occurrence(db, series, old, status="done")
    user_skipped = await _occurrence(db, series, old + timedelta(days=1), status="skipped")
    deleted = await _occurrence(db, series, old + timedelta(days=2), deleted_at=datetime.now(UTC))

    assert await auto_skip_missed_occurrences(db, sample_user.id) == 0

    for row in (done, user_skipped, deleted):
        await db.refresh(row)
        assert row.auto_skipped_at is None


# --- Completion through the ordinary lifecycle -------------------------------


async def test_completing_inside_grace_writes_done_without_a_mark(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _series(db, user_id)
    occurrence = await _occurrence(db, series, today_d - timedelta(days=GRACE_DAYS - 1))

    res = await client.post(f"/api/tasks/{occurrence.id}/complete", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["status"] == "done"
    assert res.json()["missed"] is False
    await db.refresh(occurrence)
    assert occurrence.auto_skipped_at is None
    # Auto-skip never touches a done row.
    assert await auto_skip_missed_occurrences(db, user_id) == 0


async def test_completing_a_missed_occurrence_clears_provenance_and_keeps_history(
    client, auth_and_user, db
):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _series(db, user_id)
    occurrence = await _occurrence(db, series, today_d - timedelta(days=GRACE_DAYS + 1))

    assert await auto_skip_missed_occurrences(db, user_id) == 1

    missed = await client.get(f"/api/tasks/{occurrence.id}", headers=headers)
    assert missed.status_code == 200, missed.text
    assert missed.json()["status"] == "skipped"
    assert missed.json()["missed"] is True

    res = await client.post(f"/api/tasks/{occurrence.id}/complete", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["status"] == "done"
    assert res.json()["missed"] is False
    assert res.json()["completed_at"] is not None
    await db.refresh(occurrence)
    assert occurrence.auto_skipped_at is None
    # The historical auto-skip stays legible in the task's history.
    events = (await client.get(f"/api/tasks/{occurrence.id}/events", headers=headers)).json()
    assert [event["to_status"] for event in events] == ["skipped", "done"]
    assert events[0]["reason"] == AUTO_SKIP_REASON
    assert events[0]["metadata"] == {"auto_skipped": True}


async def test_user_chosen_skip_has_no_provenance_and_is_never_missed(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _series(db, user_id)
    occurrence = await _occurrence(db, series, today_d - timedelta(days=GRACE_DAYS + 1))

    res = await client.post(
        f"/api/tasks/{occurrence.id}/skip", headers=headers, json={"reason": "sick"}
    )

    assert res.status_code == 200, res.text
    assert res.json()["status"] == "skipped"
    assert res.json()["missed"] is False
    assert await auto_skip_missed_occurrences(db, user_id) == 0
    await db.refresh(occurrence)
    assert occurrence.auto_skipped_at is None
    events = await _events(db, occurrence.id)
    assert [(event.to_status, event.reason) for event in events] == [("skipped", "sick")]


# --- The lazy materialization pass applies the rule --------------------------


async def test_lazy_pass_marks_backfilled_rows_missed_without_an_effect(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=10)
    series = await _series(
        db, sample_user.id, start_date=start, watermark=start - timedelta(days=1)
    )

    # The read a user would hit after a long absence; it backfills lazily.
    begin_effects()
    board = await read_whiteboard(db, sample_user.id)
    assert current_effects() == []

    rows = list(
        (
            await db.execute(
                select(Task).where(Task.series_id == series.id).order_by(Task.scheduled_date)
            )
        )
        .scalars()
        .all()
    )
    # Old backfilled days are immediately Missed, not open cards.
    old_rows = [row for row in rows if row.scheduled_date <= today_d - timedelta(days=GRACE_DAYS)]
    assert len(old_rows) == 9  # days today-10 .. today-2
    assert all(row.status == "skipped" for row in old_rows)
    assert all(row.missed for row in old_rows)
    # Only the grace days stay open, so the board carries at most two old cards.
    board_dates = [card.scheduled_date for card in board.zones.today if card.title == "Work out"]
    assert sorted(board_dates) == [today_d - timedelta(days=1), today_d]
