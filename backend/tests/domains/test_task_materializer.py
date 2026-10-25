"""T3 (#241): the lazy materializer turns a repeat rule into one ordinary task
row per scheduled day, through the user's local today only.

The anchor is invisible; every assertion here is about ordinary ``Task`` rows and
the read seam a user actually sees. Time is simulated by seeding the series'
watermark and by passing an explicit ``through`` date — never by sleeping.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.core.effects import begin_effects, current_effects
from app.core.time import today as today_helper
from app.core.time import week_span
from app.domains.tasks.materialization import (
    BACKFILL_DAYS,
    MATERIALIZATION_CAP_DAYS,
    materialize_occurrences,
)
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.service import list_tasks_for_week, plannable_tasks
from app.domains.tasks.whiteboard import read_whiteboard


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "materializer@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Test",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def _make_series(
    db,
    user_id: str,
    *,
    start_date: date,
    watermark: date | None,
    title: str = "Work out",
    freq: str = "daily",
    interval: int = 1,
    dow_mask: str | None = None,
    month_day: int | None = None,
    until: date | None = None,
    count: int | None = None,
    ended_at: datetime | None = None,
    scheduled_time: time | None = None,
) -> TaskSeries:
    series = TaskSeries(
        user_id=user_id,
        title=title,
        description="Daily habit",
        priority=2,
        life_area="personal",
        estimated_minutes=30,
        effort_level="medium",
        effort_category="fitness",
        scheduled_time=scheduled_time,
        source="manual",
        freq=freq,
        interval=interval,
        dow_mask=dow_mask,
        month_day=month_day,
        until=until,
        count=count,
        start_date=start_date,
        ended_at=ended_at,
        materialized_through=watermark,
    )
    db.add(series)
    await db.flush()
    return series


async def _rows(db, series_id: str, *, include_deleted: bool = False) -> list[Task]:
    query = select(Task).where(Task.series_id == series_id)
    if not include_deleted:
        query = query.where(Task.deleted_at.is_(None))
    result = await db.execute(query.order_by(Task.scheduled_date))
    return list(result.scalars().all())


def _dates(rows: list[Task]) -> list[date]:
    return [row.scheduled_date for row in rows]


# --- The rule becomes one ordinary row per scheduled day ---------------------


async def test_past_anchored_series_materializes_each_missing_day_exactly_once(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=4)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=start,
        watermark=start - timedelta(days=1),
        scheduled_time=time(9, 0),
    )

    created = await materialize_occurrences(db, sample_user.id)

    assert created == 5
    rows = await _rows(db, series.id)
    assert _dates(rows) == [start + timedelta(days=offset) for offset in range(5)]

    # Every row is an ordinary task copied from the anchor template.
    row = rows[-1]
    assert row.title == "Work out"
    assert row.description == "Daily habit"
    assert row.status == "scheduled"
    assert row.series_id == series.id
    assert row.scheduled_time == time(9, 0)
    assert row.priority == 2
    assert row.life_area == "personal"
    assert row.estimated_minutes == 30
    assert row.effort_level == "medium"
    assert row.effort_category == "fitness"
    # Board-only state is left empty for the materializer to fill later.
    assert row.board_rank is None
    assert row.note_color is None
    assert row.deferred_count == 0
    # Reference numbers come from the ordinary create seam.
    references = [task.reference_number for task in rows]
    assert len(set(references)) == len(references)
    assert all(reference >= 1000 for reference in references)

    assert series.materialized_through == today_d
    # Idempotent: a second pass over the same dates creates nothing.
    assert await materialize_occurrences(db, sample_user.id) == 0
    assert len(await _rows(db, series.id)) == 5


async def test_soft_deleted_occurrence_is_never_recreated_and_purge_does_not_resurrect_it(
    db, sample_user
):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=4)
    series = await _make_series(
        db, sample_user.id, start_date=start, watermark=start - timedelta(days=1)
    )
    deleted_day = start + timedelta(days=2)
    deleted_row = Task(
        user_id=sample_user.id,
        title="Work out",
        status="scheduled",
        scheduled_date=deleted_day,
        series_id=series.id,
        deleted_at=datetime.now(UTC),
    )
    db.add(deleted_row)
    await db.flush()

    # The soft-deleted row occupies its day: only the other two are created.
    assert await materialize_occurrences(db, sample_user.id, through=deleted_day) == 2
    all_rows = await _rows(db, series.id, include_deleted=True)
    same_day = [row for row in all_rows if row.scheduled_date == deleted_day]
    assert len(same_day) == 1  # the user's deleted row, not a resurrection
    assert same_day[0].deleted_at is not None
    assert series.materialized_through == deleted_day

    # Purging it after the watermark has passed still cannot bring it back.
    await db.delete(deleted_row)
    await db.flush()
    assert await materialize_occurrences(db, sample_user.id) == 2
    assert deleted_day not in _dates(await _rows(db, series.id, include_deleted=True))
    assert await materialize_occurrences(db, sample_user.id) == 0


# --- Caps and the no-future-rows invariant -----------------------------------


async def test_long_absence_backfills_at_most_backfill_days_and_advances_watermark(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=180)
    series = await _make_series(
        db, sample_user.id, start_date=start, watermark=start - timedelta(days=1)
    )

    created = await materialize_occurrences(db, sample_user.id)

    rows = await _rows(db, series.id)
    dates = _dates(rows)
    retroactive = [day for day in dates if day < today_d]
    assert len(retroactive) == BACKFILL_DAYS
    assert min(dates) == today_d - timedelta(days=BACKFILL_DAYS)
    assert today_d in dates
    assert created == BACKFILL_DAYS + 1
    # The watermark jumps to the considered day, so there is no retry loop.
    assert series.materialized_through == today_d
    assert await materialize_occurrences(db, sample_user.id) == 0


async def test_stale_watermark_still_materializes_today_on_the_first_call(db, sample_user):
    """A watermark more than one materialization window in the past must not
    starve today's row: the first read after a long absence reaches local today
    (the old behaviour capped the window at watermark+366, still in the past, and
    then dropped every date as older than the backfill cap)."""
    today_d = await today_helper(db, sample_user.id)
    watermark = today_d - timedelta(days=400)
    series = await _make_series(
        db, sample_user.id, start_date=watermark - timedelta(days=10), watermark=watermark
    )

    created = await materialize_occurrences(db, sample_user.id)

    rows = await _rows(db, series.id)
    dates = _dates(rows)
    assert today_d in dates
    assert max(dates) == today_d
    # The retroactive cap still bounds the history: at most BACKFILL_DAYS rows
    # before today, no matter how stale the watermark is.
    retroactive = [day for day in dates if day < today_d]
    assert len(retroactive) == BACKFILL_DAYS
    assert min(dates) == today_d - timedelta(days=BACKFILL_DAYS)
    assert created == BACKFILL_DAYS + 1
    assert series.materialized_through == today_d
    # The watermark has passed every considered date: no retry loop.
    assert await materialize_occurrences(db, sample_user.id) == 0


async def test_materialization_work_stays_bounded_by_the_per_call_window(db, sample_user):
    """One call considers at most ``MATERIALIZATION_CAP_DAYS`` of rule history,
    so an ancient series cannot make a single read generate years of dates."""
    today_d = await today_helper(db, sample_user.id)
    watermark = today_d - timedelta(days=MATERIALIZATION_CAP_DAYS + 500)
    series = await _make_series(
        db, sample_user.id, start_date=watermark - timedelta(days=10), watermark=watermark
    )

    created = await materialize_occurrences(db, sample_user.id)

    assert series.materialized_through == today_d
    assert today_d in _dates(await _rows(db, series.id))
    # Rows are the backfill tail only; older candidate dates were dropped.
    assert created == BACKFILL_DAYS + 1


async def test_explicit_future_through_never_creates_a_future_row(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    series = await _make_series(
        db, sample_user.id, start_date=today_d, watermark=today_d - timedelta(days=1)
    )

    created = await materialize_occurrences(
        db, sample_user.id, through=today_d + timedelta(days=30)
    )

    assert created == 1
    assert _dates(await _rows(db, series.id)) == [today_d]
    assert series.materialized_through == today_d


async def test_future_start_series_creates_no_row_before_its_first_date(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    watermark = today_d - timedelta(days=3)
    series = await _make_series(
        db, sample_user.id, start_date=today_d + timedelta(days=5), watermark=watermark
    )

    assert await materialize_occurrences(db, sample_user.id) == 0
    assert await _rows(db, series.id) == []
    assert series.materialized_through == watermark


# --- Bounded rules -----------------------------------------------------------


async def test_weekly_rule_materializes_only_its_weekdays(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=20)  # a 21-day window ending today
    series = await _make_series(
        db,
        sample_user.id,
        start_date=start,
        watermark=start - timedelta(days=1),
        freq="weekly",
        dow_mask="M-W-F--",
    )

    created = await materialize_occurrences(db, sample_user.id)

    window = [start + timedelta(days=offset) for offset in range(21)]
    expected = [day for day in window if day.weekday() in (0, 2, 4)]
    assert _dates(await _rows(db, series.id)) == expected
    assert created == len(expected)


async def test_monthly_rule_materializes_its_day_of_month(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    this_month_first = today_d.replace(day=1)
    # Anchored on last month's 1st so both rule dates sit inside the 60-day
    # retroactive backfill window regardless of today's date.
    start = (this_month_first - timedelta(days=1)).replace(day=1)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=start,
        watermark=start - timedelta(days=1),
        freq="monthly",
        month_day=1,
    )

    created = await materialize_occurrences(db, sample_user.id)

    assert _dates(await _rows(db, series.id)) == [start, this_month_first]
    assert created == 2


async def test_until_exhaustion_stops_generation_and_still_advances_the_watermark(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=10)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=start,
        watermark=start - timedelta(days=1),
        until=start + timedelta(days=2),
    )

    assert await materialize_occurrences(db, sample_user.id) == 3
    assert _dates(await _rows(db, series.id)) == [
        start + timedelta(days=offset) for offset in range(3)
    ]
    # The rule is spent, but the watermark still moves to the considered window.
    assert series.materialized_through == today_d
    assert await materialize_occurrences(db, sample_user.id) == 0


async def test_count_exhaustion_stops_generation(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    start = today_d - timedelta(days=10)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=start,
        watermark=start - timedelta(days=1),
        count=2,
    )

    assert await materialize_occurrences(db, sample_user.id) == 2
    assert _dates(await _rows(db, series.id)) == [start, start + timedelta(days=1)]
    assert await materialize_occurrences(db, sample_user.id) == 0


async def test_stopped_series_creates_nothing(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=2),
        watermark=today_d - timedelta(days=3),
        ended_at=datetime.now(UTC),
    )

    assert await materialize_occurrences(db, sample_user.id) == 0
    assert await _rows(db, series.id) == []


# --- Effects and one-off rows -------------------------------------------------


async def test_materializer_declares_the_tasks_effect_only_when_asked(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    await _make_series(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=1),
        watermark=today_d - timedelta(days=2),
    )

    begin_effects()
    assert await materialize_occurrences(db, sample_user.id) == 2
    # The default (read-path/job parity) declares nothing.
    assert current_effects() == []

    await _make_series(
        db,
        sample_user.id,
        title="Meditate",
        start_date=today_d - timedelta(days=1),
        watermark=today_d - timedelta(days=2),
    )
    begin_effects()
    assert await materialize_occurrences(db, sample_user.id, emit_effect=True) == 2
    assert current_effects() == ["tasks"]

    begin_effects()
    assert await materialize_occurrences(db, sample_user.id, emit_effect=True) == 0
    assert current_effects() == []


async def test_one_off_tasks_are_untouched(db, sample_user):
    one_off = Task(user_id=sample_user.id, title="Buy milk", status="confirmed")
    db.add(one_off)
    await db.flush()

    assert await materialize_occurrences(db, sample_user.id) == 0

    await db.refresh(one_off)
    assert one_off.scheduled_date is None
    assert one_off.series_id is None
    tasks = list((await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars())
    assert len(tasks) == 1


# --- Read hooks: materialize before answering, never declare an effect --------


async def test_whiteboard_read_materializes_today_without_declaring_an_effect(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=2),
        watermark=today_d - timedelta(days=3),
    )

    begin_effects()
    board = await read_whiteboard(db, sample_user.id)

    assert current_effects() == []
    assert "Work out" in [card.title for card in board.zones.today]
    assert today_d in _dates(await _rows(db, series.id))


async def test_week_read_materializes_today_without_declaring_an_effect(db, sample_user):
    today_d = await today_helper(db, sample_user.id)
    monday, _ = week_span(today_d)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=1),
        watermark=today_d - timedelta(days=2),
    )

    begin_effects()
    week = await list_tasks_for_week(db, sample_user.id, monday)

    assert current_effects() == []
    assert today_d in _dates(week)
    assert today_d in _dates(await _rows(db, series.id))


async def test_plannable_read_materializes_missing_days_without_declaring_an_effect(
    db, sample_user
):
    today_d = await today_helper(db, sample_user.id)
    series = await _make_series(
        db,
        sample_user.id,
        start_date=today_d - timedelta(days=2),
        watermark=today_d - timedelta(days=3),
    )

    begin_effects()
    owed = await plannable_tasks(db, sample_user.id, today_d)

    assert current_effects() == []
    # The past occurrences the read just created are owed today; today's own
    # occurrence is today's plan, not the rail.
    assert "Work out" in [task.title for task in owed]
    assert _dates(await _rows(db, series.id)) == [
        today_d - timedelta(days=2),
        today_d - timedelta(days=1),
        today_d,
    ]


async def test_whiteboard_http_read_materializes_and_emits_no_effect(client, auth_and_user, db):
    headers, user_id = auth_and_user
    today_d = await today_helper(db, user_id)
    series = await _make_series(
        db, user_id, start_date=today_d, watermark=today_d - timedelta(days=1)
    )

    res = await client.get("/api/tasks/whiteboard", headers=headers)

    assert res.status_code == 200, res.text
    assert "x-data-effects" not in res.headers
    today_titles = [card["title"] for card in res.json()["zones"]["today"]]
    assert today_titles.count("Work out") == 1
    assert today_d in _dates(await _rows(db, series.id))
