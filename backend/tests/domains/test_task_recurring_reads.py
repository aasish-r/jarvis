"""T6 (#242): recurring-task read surfaces and goal effort.

Two read contracts are pinned here, through the seams a caller actually uses:

* the whiteboard card read model carries the repeat label so the board can show
  its quiet repeat badge, while zone/carried/future semantics stay unchanged;
* the goal effort read counts each completed recurring occurrence once, inside
  the counted window, and still counts one-off confirmed tasks exactly as before.

Auto-skip itself is T4; a Missed row is seeded directly through
``Task.auto_skipped_at`` (the provenance field that already exists).
"""

from datetime import UTC, date, datetime, timedelta

from app.core.auth.service import create_token
from app.core.time import today as today_helper
from app.domains.goals.aggregation import list_momentum, list_open_goals
from app.domains.goals.models import Goal
from app.domains.tasks.models import Task, TaskSeries

DAY = date(2026, 10, 23)
ZONE_NAMES = ("today", "this_week", "someday", "crossed_off")


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _series(db, user_id: str, *, goal_id: str | None = None) -> TaskSeries:
    today_d = await today_helper(db, user_id)
    series = TaskSeries(
        user_id=user_id,
        title="Work out",
        freq="daily",
        interval=1,
        start_date=today_d - timedelta(days=10),
        goal_id=goal_id,
        # Watermarked at the real local today, so a read's lazy catch-up is a
        # no-op and these tests assert the read contract alone.
        materialized_through=today_d,
    )
    db.add(series)
    await db.flush()
    return series


async def _task(db, user_id: str, title: str, **fields) -> Task:
    task = Task(user_id=user_id, title=title, **fields)
    db.add(task)
    await db.flush()
    return task


# --- Whiteboard card read model ---------------------------------------------


async def test_whiteboard_card_carries_the_repeat_label(client, db, sample_user):
    user = sample_user
    today_d = await today_helper(db, user.id)
    series = await _series(db, user.id)
    occurrence = await _task(
        db,
        user.id,
        "Work out",
        status="scheduled",
        scheduled_date=today_d,
        series_id=series.id,
    )
    one_off = await _task(db, user.id, "Buy milk", status="confirmed")

    res = await client.get("/api/tasks/whiteboard", headers=_headers(user.id))

    assert res.status_code == 200, res.text
    today_cards = {card["task_id"]: card for card in res.json()["zones"]["today"]}
    assert today_cards[occurrence.id]["repeat_label"] == "Daily"
    assert one_off.id not in today_cards  # unscheduled confirmed task is SOMEDAY
    someday = {card["task_id"]: card for card in res.json()["zones"]["someday"]}
    assert someday[one_off.id]["repeat_label"] is None


async def test_whiteboard_carried_occurrence_keeps_its_badge_and_creates_no_future_card(
    client, db, sample_user
):
    user = sample_user
    today_d = await today_helper(db, user.id)
    series = await _series(db, user.id)
    # Inside the two-day grace window, so the lazy auto-skip pass leaves it open.
    carried = await _task(
        db,
        user.id,
        "Work out",
        status="scheduled",
        scheduled_date=today_d - timedelta(days=1),
        series_id=series.id,
    )
    today_occurrence = await _task(
        db,
        user.id,
        "Work out today",
        status="scheduled",
        scheduled_date=today_d,
        series_id=series.id,
    )

    res = await client.get("/api/tasks/whiteboard", headers=_headers(user.id))

    assert res.status_code == 200, res.text
    body = res.json()
    today = {card["task_id"]: card for card in body["zones"]["today"]}
    assert today[carried.id]["carried_days"] == 1
    assert today[carried.id]["repeat_label"] == "Daily"
    assert today[today_occurrence.id]["repeat_label"] == "Daily"
    # The read model never invents a future card: every dated card is <= today.
    for zone in ZONE_NAMES:
        for card in body["zones"][zone]:
            assert (
                card["scheduled_date"] is None or card["scheduled_date"] <= today_d.isoformat()
            ), card


# --- Goal effort: one OR branch for completed recurring occurrences ----------


async def _goal(db, user_id: str) -> Goal:
    goal = Goal(user_id=user_id, name="Get fit", category="fitness", life_area="personal")
    db.add(goal)
    await db.flush()
    return goal


async def test_open_goals_effort_counts_completed_occurrences_once(db, sample_user):
    user = sample_user
    goal = await _goal(db, user.id)
    series = await _series(db, user.id, goal_id=goal.id)
    today_d = await today_helper(db, user.id)
    now = datetime.now(UTC).replace(tzinfo=None)

    # One-off branch (unchanged): a confirmed task created inside the last week.
    await _task(db, user.id, "One-off confirmed", status="confirmed", goal_id=goal.id)
    # Recurring branch: a completed occurrence inside the window counts once.
    await _task(
        db,
        user.id,
        "Workout done",
        status="done",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d,
        completed_at=now,
    )
    # A second completed day also counts (adherence, one per day).
    await _task(
        db,
        user.id,
        "Workout done yesterday",
        status="done",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d - timedelta(days=1),
        completed_at=now - timedelta(days=1),
    )
    # Open occurrence: not effort. (A different day than the completed rows, so
    # the series' one-occurrence-per-day index stays satisfied.)
    await _task(
        db,
        user.id,
        "Workout open",
        status="scheduled",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d + timedelta(days=1),
    )
    # Missed occurrence (T4 provenance): skipped, so never effort.
    await _task(
        db,
        user.id,
        "Workout missed",
        status="skipped",
        goal_id=goal.id,
        series_id=series.id,
        auto_skipped_at=now,
        scheduled_date=today_d - timedelta(days=2),
    )
    # A completed occurrence older than the window does not count.
    await _task(
        db,
        user.id,
        "Workout done long ago",
        status="done",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d - timedelta(days=30),
        completed_at=now - timedelta(days=30),
    )

    goals = await list_open_goals(db, user.id)

    assert [goal["id"] for goal in goals] == [goal.id]
    # 1 one-off + 2 completed occurrences; open/missed/old-row contribute nothing.
    assert goals[0]["effort_this_week"] == 3


async def test_momentum_counts_completed_occurrences_inside_each_week(db, sample_user):
    user = sample_user
    goal = await _goal(db, user.id)
    series = await _series(db, user.id, goal_id=goal.id)
    today_d = await today_helper(db, user.id)
    now = datetime.now(UTC).replace(tzinfo=None)
    current_week_start = today_d - timedelta(days=today_d.weekday())
    previous_week_completion = now - timedelta(days=today_d.weekday() + 3)

    await _task(db, user.id, "One-off confirmed", status="confirmed", goal_id=goal.id)
    await _task(
        db,
        user.id,
        "Done this week",
        status="done",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d,
        completed_at=now,
    )
    await _task(
        db,
        user.id,
        "Done last week",
        status="done",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=current_week_start - timedelta(days=1),
        completed_at=previous_week_completion,
    )
    # Any unresolved past day works; avoid the two dates already seeded above so
    # the fixture does not collide with the (series_id, scheduled_date) unique
    # index on the days where today-2 lands on last Sunday.
    seeded_days = {today_d, current_week_start - timedelta(days=1)}
    open_day = next(
        day
        for day in (today_d - timedelta(days=offset) for offset in range(2, 7))
        if day not in seeded_days
    )
    await _task(
        db,
        user.id,
        "Open this week",
        status="scheduled",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=open_day,
    )

    momentum = await list_momentum(db, user.id)

    assert [entry["id"] for entry in momentum] == [goal.id]
    # Four weeks, oldest → current: last week 1 completed occurrence, this week
    # 1 one-off + 1 completed occurrence.
    assert momentum[0]["weeks"] == [0, 0, 1, 2]


async def test_goal_effort_leaves_one_off_done_counting_unchanged(db, sample_user):
    """The new branch is scoped to recurring rows: a one-off done task is still
    not effort (the pre-existing rule counts confirmed-created rows only)."""
    user = sample_user
    goal = await _goal(db, user.id)
    await _task(
        db,
        user.id,
        "One-off done",
        status="done",
        goal_id=goal.id,
        completed_at=datetime.now(UTC).replace(tzinfo=None),
    )

    goals = await list_open_goals(db, user.id)

    assert goals[0]["effort_this_week"] == 0


async def test_goal_task_list_includes_occurrences_and_survives_goal_deletion(db, sample_user):
    """Occurrences are ordinary tasks: the goal filter returns them and deleting
    the goal keeps its pre-existing behavior (the row stays readable)."""
    from app.domains.tasks.schemas import TaskFilter
    from app.domains.tasks.service import list_tasks

    user = sample_user
    goal = await _goal(db, user.id)
    series = await _series(db, user.id, goal_id=goal.id)
    today_d = await today_helper(db, user.id)
    occurrence = await _task(
        db,
        user.id,
        "Workout today",
        status="scheduled",
        goal_id=goal.id,
        series_id=series.id,
        scheduled_date=today_d,
    )

    rows = await list_tasks(db, user.id, filters=TaskFilter(goal_id=goal.id))
    assert [row.id for row in rows] == [occurrence.id]

    await db.delete(goal)
    await db.flush()
    assert (await db.get(Task, occurrence.id)) is not None
