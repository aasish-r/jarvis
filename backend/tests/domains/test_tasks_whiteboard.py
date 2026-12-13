"""The one whiteboard read (#219).

The board is a **view over tasks**: four zones derived from the existing
scheduling fields, carried markers, honest counts and a deterministic order.
These tests drive ``GET /api/tasks/whiteboard`` against the real test database
and assert the read's contract, not its SQL. Because the route is a named read
(like ``plannable_tasks``), purity is a first-class assertion too: reading the
board never writes a task, an event, or signal state.
"""

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select

from app.core.auth.service import create_token
from app.core.models import User
from app.core.time import day_bounds, to_naive_utc
from app.core.time import today as today_helper
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task

# A user-local (Asia/Kolkata) Friday; the read is always driven by the explicit
# date param so the tests never depend on when they run.
DAY = date(2026, 10, 23)
ZONE_NAMES = {"today", "this_week", "someday", "crossed_off"}


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _read(client, user_id: str, *, day=DAY, order: str | None = None):
    params = {} if day is None else {"date": day.isoformat()}
    if order is not None:
        params["order"] = order
    return await client.get("/api/tasks/whiteboard", headers=_headers(user_id), params=params)


async def _task(db, user_id: str, title: str, **fields) -> Task:
    task = Task(user_id=user_id, title=title, **fields)
    db.add(task)
    await db.flush()
    return task


async def _other_user(db, email: str = "other@example.com") -> User:
    user = User(email=email, password_hash="x", name="Other")
    db.add(user)
    await db.flush()
    return user


def _cards(body: dict, zone: str) -> list[dict]:
    return body["zones"][zone]


def _ids(body: dict, zone: str) -> list[str]:
    return [card["task_id"] for card in body["zones"][zone]]


async def test_read_buckets_open_tasks_into_the_four_zones(client, db, sample_user):
    user = sample_user

    carried = await _task(
        db, user.id, "Carried", status="scheduled", scheduled_date=DAY - timedelta(days=2)
    )
    today = await _task(db, user.id, "Today", status="scheduled", scheduled_date=DAY)
    tomorrow = await _task(
        db, user.id, "Tomorrow", status="scheduled", scheduled_date=DAY + timedelta(days=1)
    )
    day_seven = await _task(
        db, user.id, "Day seven", status="scheduled", scheduled_date=DAY + timedelta(days=7)
    )
    day_eight = await _task(
        db, user.id, "Day eight", status="scheduled", scheduled_date=DAY + timedelta(days=8)
    )
    unscheduled_confirmed = await _task(db, user.id, "Confirmed", status="confirmed")
    unscheduled_pending = await _task(db, user.id, "Pending review", status="pending_review")
    unscheduled_scheduled = await _task(db, user.id, "Odd state", status="scheduled")
    skipped = await _task(db, user.id, "Skipped", status="skipped")
    done_yesterday = await _task(
        db,
        user.id,
        "Done yesterday",
        status="done",
        completed_at=to_naive_utc(
            datetime.combine(DAY - timedelta(days=1), time(12, 0), tzinfo=UTC)
        ),
    )
    done_today = await _task(
        db,
        user.id,
        "Done today",
        status="done",
        completed_at=to_naive_utc(datetime.combine(DAY, time(12, 0), tzinfo=UTC)),
    )
    deleted = await _task(
        db,
        user.id,
        "Deleted",
        status="scheduled",
        scheduled_date=DAY,
        deleted_at=datetime(2026, 10, 23, 8, 0, 0),
    )

    body = (await _read(client, user.id)).json()

    assert set(body["zones"]) == ZONE_NAMES
    assert set(_ids(body, "today")) == {carried.id, today.id}
    assert set(_ids(body, "this_week")) == {tomorrow.id, day_seven.id}
    # Scheduled beyond the week is SOMEDAY and keeps its date for a client badge.
    assert set(_ids(body, "someday")) == {
        unscheduled_confirmed.id,
        unscheduled_pending.id,
        day_eight.id,
    }
    far_card = next(card for card in _cards(body, "someday") if card["task_id"] == day_eight.id)
    assert far_card["scheduled_date"] == (DAY + timedelta(days=8)).isoformat()
    assert set(_ids(body, "crossed_off")) == {done_today.id}
    for absent in (unscheduled_scheduled, skipped, done_yesterday, deleted):
        assert absent.id not in {
            card["task_id"] for zone in body["zones"].values() for card in zone
        }

    # Counts are plain facts about the zones, never a target or a truncation.
    assert body["counts"] == {zone: len(body["zones"][zone]) for zone in ZONE_NAMES}
    assert body["counts"] == {"today": 2, "this_week": 2, "someday": 3, "crossed_off": 1}


async def test_carried_days_marks_earlier_days_inside_today(client, db, sample_user):
    user = sample_user
    carried_two = await _task(
        db, user.id, "Carried two", status="scheduled", scheduled_date=DAY - timedelta(days=2)
    )
    carried_five = await _task(
        db, user.id, "Carried five", status="scheduled", scheduled_date=DAY - timedelta(days=5)
    )
    scheduled_today = await _task(db, user.id, "Today", status="scheduled", scheduled_date=DAY)
    this_week = await _task(
        db, user.id, "This week", status="scheduled", scheduled_date=DAY + timedelta(days=2)
    )

    body = (await _read(client, user.id)).json()
    cards = {card["task_id"]: card for zone in body["zones"].values() for card in zone}

    assert cards[carried_two.id]["carried_days"] == 2
    assert cards[carried_five.id]["carried_days"] == 5
    assert cards[scheduled_today.id]["carried_days"] == 0
    assert cards[this_week.id]["carried_days"] == 0
    # A carried card stays in TODAY: there is no fifth zone and nothing moved.
    assert {carried_two.id, carried_five.id, scheduled_today.id} <= set(_ids(body, "today"))


async def test_card_matches_the_web_contract(client, db, sample_user):
    user = sample_user
    task = await _task(
        db,
        user.id,
        "Shape me",
        status="scheduled",
        life_area="work",
        scheduled_date=DAY,
        scheduled_time=time(9, 30),
        due_date=DAY + timedelta(days=1),
        estimated_minutes=25,
        deferred_count=2,
        board_rank=2,
        note_color="clay",
        added_by="assistant",
    )

    body = (await _read(client, user.id)).json()
    card = _cards(body, "today")[0]

    assert card == {
        "task_id": task.id,
        "status": "scheduled",
        "reference": f"T-{task.reference_number}",
        "title": "Shape me",
        "zone": "today",
        "created_at": task.created_at.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z"),
        "life_area": "work",
        "estimated_minutes": 25,
        "scheduled_date": DAY.isoformat(),
        "scheduled_time": "09:30:00",
        "due_date": (DAY + timedelta(days=1)).isoformat(),
        "completed_at": None,
        "deferred_count": 2,
        "carried_days": 0,
        "board_rank": 2,
        "note_color": "clay",
        "added_by": "assistant",
        # T6 (#242): a one-off card never carries a repeat label.
        "repeat_label": None,
        # The series identity behind the quiet day token; None for a one-off.
        "series_id": None,
    }
    assert body["date"] == DAY.isoformat()
    assert body["order_mode"] in {"coach", "mine"}


async def test_crossed_off_uses_the_half_open_local_day_window(client, db, sample_user):
    user = sample_user
    local_start, local_end = await day_bounds(db, user.id, DAY)
    start = to_naive_utc(local_start)
    end = to_naive_utc(local_end)

    just_before = await _task(
        db, user.id, "Just before", status="done", completed_at=start - timedelta(seconds=1)
    )
    at_start = await _task(db, user.id, "At start", status="done", completed_at=start)
    just_before_end = await _task(
        db, user.id, "Just before end", status="done", completed_at=end - timedelta(seconds=1)
    )
    at_end = await _task(db, user.id, "At end", status="done", completed_at=end)

    body = (await _read(client, user.id)).json()

    assert set(_ids(body, "crossed_off")) == {at_start.id, just_before_end.id}
    assert just_before.id not in _ids(body, "crossed_off")
    assert at_end.id not in _ids(body, "crossed_off")


async def test_crossed_off_card_carries_a_utc_instant(client, db, sample_user):
    user = sample_user
    completed_at = to_naive_utc(datetime(2026, 10, 23, 10, 15, 0, tzinfo=UTC))
    task = await _task(db, user.id, "Crossed", status="done", completed_at=completed_at)

    body = (await _read(client, user.id)).json()
    card = _cards(body, "crossed_off")[0]

    assert card["task_id"] == task.id
    # The UI renders this in the user's local time; a naive string would be
    # read as browser-local and land hours off.
    assert card["completed_at"] == "2026-10-23T10:15:00Z"


async def test_read_is_owner_scoped(client, db, sample_user):
    other = await _other_user(db)
    await _task(db, other.id, "Other's task", status="scheduled", scheduled_date=DAY)
    own = await _task(db, sample_user.id, "Mine", status="scheduled", scheduled_date=DAY)

    body = (await _read(client, sample_user.id)).json()
    assert set(_ids(body, "today")) == {own.id}
    assert all(card["task_id"] != other.id for zone in body["zones"].values() for card in zone)


async def test_date_defaults_to_the_user_local_today(client, db, sample_user):
    user = sample_user
    local_today = await today_helper(db, user.id)
    task = await _task(db, user.id, "Today", status="scheduled", scheduled_date=local_today)

    response = await _read(client, user.id, day=None)
    body = response.json()

    assert response.status_code == 200
    assert body["date"] == local_today.isoformat()
    assert task.id in _ids(body, "today")


async def test_an_explicit_date_resolves_that_user_local_day(client, db, sample_user):
    user = sample_user
    scheduled = await _task(db, user.id, "Scheduled", status="scheduled", scheduled_date=DAY)

    on_the_day = (await _read(client, user.id, day=DAY)).json()
    day_before = (await _read(client, user.id, day=DAY - timedelta(days=1))).json()

    assert scheduled.id in _ids(on_the_day, "today")
    assert scheduled.id in _ids(day_before, "this_week")
    assert scheduled.id not in _ids(day_before, "today")


async def test_today_orders_by_rank_then_created_at_then_id(client, db, sample_user):
    user = sample_user
    no_rank_oldest = await _task(
        db,
        user.id,
        "No rank",
        status="scheduled",
        scheduled_date=DAY,
        created_at=datetime(2026, 10, 1, 9, 0, 0),
    )
    rank_five_later = await _task(
        db,
        user.id,
        "Rank five later",
        status="scheduled",
        scheduled_date=DAY,
        board_rank=5,
        created_at=datetime(2026, 10, 2, 9, 0, 0),
    )
    rank_five_earlier = await _task(
        db,
        user.id,
        "Rank five earlier",
        status="scheduled",
        scheduled_date=DAY,
        board_rank=5,
        created_at=datetime(2026, 10, 1, 9, 0, 0),
    )
    tie_one = await _task(
        db,
        user.id,
        "Tie one",
        status="scheduled",
        scheduled_date=DAY,
        board_rank=1,
        created_at=datetime(2026, 10, 3, 9, 0, 0),
    )
    tie_two = await _task(
        db,
        user.id,
        "Tie two",
        status="scheduled",
        scheduled_date=DAY,
        board_rank=1,
        created_at=datetime(2026, 10, 3, 9, 0, 0),
    )

    body = (await _read(client, user.id)).json()
    expected = sorted([tie_one.id, tie_two.id], key=lambda task_id: task_id) + [
        rank_five_earlier.id,
        rank_five_later.id,
        no_rank_oldest.id,
    ]

    assert _ids(body, "today") == expected


async def test_this_week_orders_by_date_then_time_then_rank_then_created_at(
    client, db, sample_user
):
    user = sample_user
    later_day = await _task(
        db, user.id, "Later day", status="scheduled", scheduled_date=DAY + timedelta(days=2)
    )
    no_time = await _task(
        db, user.id, "No time", status="scheduled", scheduled_date=DAY + timedelta(days=1)
    )
    afternoon = await _task(
        db,
        user.id,
        "Afternoon",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=1),
        scheduled_time=time(15, 0),
    )
    no_rank_late = await _task(
        db,
        user.id,
        "No rank, later created",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=1),
        scheduled_time=time(9, 0),
        created_at=datetime(2026, 10, 2, 9, 0, 0),
    )
    rank_one_early = await _task(
        db,
        user.id,
        "Rank one, earlier created",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=1),
        scheduled_time=time(9, 0),
        board_rank=1,
        created_at=datetime(2026, 10, 1, 9, 0, 0),
    )
    rank_one_late = await _task(
        db,
        user.id,
        "Rank one, later created",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=1),
        scheduled_time=time(9, 0),
        board_rank=1,
        created_at=datetime(2026, 10, 2, 9, 0, 0),
    )

    body = (await _read(client, user.id)).json()

    assert _ids(body, "this_week") == [
        rank_one_early.id,
        rank_one_late.id,
        no_rank_late.id,
        afternoon.id,
        no_time.id,
        later_day.id,
    ]


async def test_crossed_off_orders_by_completed_at_descending(client, db, sample_user):
    user = sample_user
    local_start, _ = await day_bounds(db, user.id, DAY)
    start = to_naive_utc(local_start)
    first = await _task(
        db, user.id, "First", status="done", completed_at=start + timedelta(hours=1)
    )
    third = await _task(
        db, user.id, "Third", status="done", completed_at=start + timedelta(hours=3)
    )
    second = await _task(
        db, user.id, "Second", status="done", completed_at=start + timedelta(hours=2)
    )
    tie_a = await _task(
        db, user.id, "Tie A", status="done", completed_at=start + timedelta(hours=4)
    )
    tie_b = await _task(
        db, user.id, "Tie B", status="done", completed_at=start + timedelta(hours=4)
    )

    body = (await _read(client, user.id)).json()
    expected_ties = [tie.id for tie in sorted([tie_a, tie_b], key=lambda task: task.id)]

    assert _ids(body, "crossed_off") == expected_ties + [third.id, second.id, first.id]


async def test_someday_mine_orders_by_rank_then_created_at(client, db, sample_user):
    user = sample_user
    rank_two_earlier = await _task(
        db,
        user.id,
        "Rank two earlier",
        status="confirmed",
        board_rank=2,
        created_at=datetime(2026, 10, 1, 9, 0, 0),
    )
    rank_two_later = await _task(
        db,
        user.id,
        "Rank two later",
        status="confirmed",
        board_rank=2,
        created_at=datetime(2026, 10, 2, 9, 0, 0),
    )
    no_rank_oldest = await _task(
        db,
        user.id,
        "No rank oldest",
        status="confirmed",
        created_at=datetime(2026, 8, 1, 9, 0, 0),
    )

    body = (await _read(client, user.id, order="mine")).json()

    assert body["order_mode"] == "mine"
    assert body["coach_order"] is None
    assert _ids(body, "someday") == [rank_two_earlier.id, rank_two_later.id, no_rank_oldest.id]


async def test_order_mode_is_derived_from_someday_ranks(client, db, sample_user):
    user = sample_user
    unranked = await _task(db, user.id, "Unranked", status="confirmed")
    ranked = await _task(db, user.id, "Ranked", status="confirmed", board_rank=4)

    derived_mine = (await _read(client, user.id)).json()
    assert derived_mine["order_mode"] == "mine"
    assert derived_mine["coach_order"] is None

    await db.delete(ranked)
    await db.flush()
    derived_coach = (await _read(client, user.id)).json()
    assert derived_coach["order_mode"] == "coach"
    assert [entry["task_id"] for entry in derived_coach["coach_order"]] == [unranked.id]

    # Explicit order always wins over the derivation.
    explicit_mine = (await _read(client, user.id, order="mine")).json()
    assert explicit_mine["order_mode"] == "mine"
    assert explicit_mine["coach_order"] is None


async def test_explicit_coach_order_wins_over_ranks(client, db, sample_user):
    user = sample_user
    await _task(db, user.id, "Ranked one", status="confirmed", board_rank=1)
    ranked_two = await _task(db, user.id, "Ranked two", status="confirmed", board_rank=2)

    body = (await _read(client, user.id, order="coach")).json()

    assert body["order_mode"] == "coach"
    assert body["coach_order"] is not None
    assert len(body["coach_order"]) == len(_cards(body, "someday"))
    assert [entry["task_id"] for entry in body["coach_order"]] == _ids(body, "someday")
    assert ranked_two.id in _ids(body, "someday")


async def test_coach_order_is_deterministic_with_reasons(client, db, sample_user):
    user = sample_user
    due_tomorrow = await _task(
        db, user.id, "Due tomorrow", status="confirmed", due_date=DAY + timedelta(days=1)
    )
    due_in_six = await _task(
        db, user.id, "Due in six", status="confirmed", due_date=DAY + timedelta(days=6)
    )
    parked_forty = await _task(
        db,
        user.id,
        "Parked forty",
        status="confirmed",
        created_at=datetime(2026, 9, 13, 9, 0, 0),
    )
    moved_four = await _task(
        db,
        user.id,
        "Moved four",
        status="confirmed",
        deferred_count=4,
        created_at=datetime(2026, 10, 13, 9, 0, 0),
    )
    not_moved = await _task(
        db,
        user.id,
        "Not moved",
        status="confirmed",
        created_at=datetime(2026, 10, 13, 9, 0, 0),
    )
    quick_win = await _task(
        db,
        user.id,
        "Quick win",
        status="confirmed",
        estimated_minutes=15,
        created_at=datetime(2026, 10, 18, 9, 0, 0),
    )
    slower = await _task(
        db,
        user.id,
        "Slower",
        status="confirmed",
        estimated_minutes=60,
        created_at=datetime(2026, 10, 18, 9, 0, 0),
    )
    young = await _task(
        db,
        user.id,
        "Young",
        status="confirmed",
        created_at=datetime(2026, 10, 22, 9, 0, 0),
    )

    body = (await _read(client, user.id, order="coach")).json()
    expected = [
        due_tomorrow.id,
        due_in_six.id,
        parked_forty.id,
        moved_four.id,
        not_moved.id,
        quick_win.id,
        slower.id,
        young.id,
    ]
    assert _ids(body, "someday") == expected
    assert [entry["task_id"] for entry in body["coach_order"]] == expected

    reasons = {entry["task_id"]: entry["reason"] for entry in body["coach_order"]}
    assert reasons[due_tomorrow.id] == "Due tomorrow"
    assert reasons[due_in_six.id] == "Due in 6 days"
    assert reasons[parked_forty.id] == "Parked 40 days"
    assert reasons[moved_four.id] == "Moved 4×"
    assert reasons[quick_win.id] == "Quick win · 15 min"
    assert all(reason for reason in reasons.values())
    for shaming in ("overdue", "behind", "late", "score"):
        assert all(shaming not in reason.lower() for reason in reasons.values())

    # Same read, same order: no LLM, no random reshuffle.
    again = (await _read(client, user.id, order="coach")).json()
    assert _ids(again, "someday") == expected
    assert again["coach_order"] == body["coach_order"]


async def test_reading_the_board_writes_nothing(client, db, sample_user):
    user = sample_user
    task = await _task(
        db,
        user.id,
        "Read me",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=3),
        deferred_count=2,
        board_rank=7,
        note_color="sage",
    )
    before = (task.status, task.scheduled_date, task.deferred_count, task.updated_at)

    response = await _read(client, user.id)
    assert response.status_code == 200

    await db.refresh(task)
    after = (task.status, task.scheduled_date, task.deferred_count, task.updated_at)
    assert after == before
    assert (await db.execute(select(func.count()).select_from(TaskEvent))).scalar_one() == 0
    assert not db.new and not db.dirty


async def test_a_carried_card_stays_carried_across_reads_without_writes(client, db, sample_user):
    """Opening the board never moves or re-dates a card, on any read."""
    user = sample_user
    task = await _task(
        db,
        user.id,
        "Carried across",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=3),
        deferred_count=2,
    )
    before = (task.status, task.scheduled_date, task.deferred_count, task.updated_at)

    first = (await _read(client, user.id)).json()
    second = (await _read(client, user.id)).json()

    for body in (first, second):
        cards = {card["task_id"]: card for zone in body["zones"].values() for card in zone}
        assert cards[task.id]["zone"] == "today"
        assert cards[task.id]["carried_days"] == 3
    await db.refresh(task)
    assert (task.status, task.scheduled_date, task.deferred_count, task.updated_at) == before
    assert (await db.execute(select(func.count()).select_from(TaskEvent))).scalar_one() == 0
    assert not db.new and not db.dirty


async def test_the_crossed_pile_resets_at_local_midnight_without_writes(client, db, sample_user):
    """A new local day clears the crossed pile; no scheduler or batch job runs."""
    user = sample_user
    local_start, local_end = await day_bounds(db, user.id, DAY)
    start = to_naive_utc(local_start)
    end = to_naive_utc(local_end)

    before_start = await _task(
        db, user.id, "Before midnight", status="done", completed_at=start - timedelta(seconds=1)
    )
    at_start = await _task(db, user.id, "At midnight", status="done", completed_at=start)
    before_end = await _task(
        db, user.id, "Just before next", status="done", completed_at=end - timedelta(seconds=1)
    )
    at_end = await _task(db, user.id, "Next midnight", status="done", completed_at=end)
    carried = await _task(
        db,
        user.id,
        "Carried into the new day",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
        deferred_count=1,
    )
    snapshots = {
        task.id: (task.status, task.scheduled_date, task.completed_at, task.deferred_count)
        for task in (before_start, at_start, before_end, at_end, carried)
    }

    previous = (await _read(client, user.id, day=DAY - timedelta(days=1))).json()
    current = (await _read(client, user.id, day=DAY)).json()
    following = (await _read(client, user.id, day=DAY + timedelta(days=1))).json()

    assert set(_ids(previous, "crossed_off")) == {before_start.id}
    assert set(_ids(current, "crossed_off")) == {at_start.id, before_end.id}
    assert set(_ids(following, "crossed_off")) == {at_end.id}

    # The open card did not need a write to become carried: the read derives it.
    assert carried.id in _ids(current, "today")
    carried_card = next(card for card in _cards(current, "today") if card["task_id"] == carried.id)
    assert carried_card["carried_days"] == 1

    for task in (before_start, at_start, before_end, at_end, carried):
        await db.refresh(task)
        assert (task.status, task.scheduled_date, task.completed_at, task.deferred_count) == (
            snapshots[task.id]
        )
    assert (await db.execute(select(func.count()).select_from(TaskEvent))).scalar_one() == 0
    assert not db.new and not db.dirty


async def test_a_task_scheduled_far_ahead_is_someday_with_its_date(client, db, sample_user):
    far = await _task(
        db,
        sample_user.id,
        "Next quarter",
        status="scheduled",
        scheduled_date=DAY + timedelta(days=60),
    )

    body = (await _read(client, sample_user.id)).json()

    card = next(card for card in _cards(body, "someday") if card["task_id"] == far.id)
    assert card["scheduled_date"] == (DAY + timedelta(days=60)).isoformat()
    assert card["zone"] == "someday"


async def test_a_task_skipped_today_stays_on_today_and_leaves_tomorrow(client, db, sample_user):
    day_start, _ = await day_bounds(db, sample_user.id, DAY)
    skipped = await _task(db, sample_user.id, "Skipped now", status="skipped", scheduled_date=DAY)
    skipped.updated_at = day_start + timedelta(hours=3)
    await db.flush()

    today_body = (await _read(client, sample_user.id)).json()
    next_body = (await _read(client, sample_user.id, day=DAY + timedelta(days=1))).json()

    card = next(card for card in _cards(today_body, "today") if card["task_id"] == skipped.id)
    assert card["status"] == "skipped"
    assert skipped.id not in _ids(next_body, "today")


async def test_a_started_task_reports_its_status(client, db, sample_user):
    started = await _task(db, sample_user.id, "Underway", status="in_progress", scheduled_date=DAY)

    body = (await _read(client, sample_user.id)).json()

    card = next(card for card in _cards(body, "today") if card["task_id"] == started.id)
    assert card["status"] == "in_progress"
