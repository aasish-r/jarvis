"""T10 (#310): the quiet Missed/owed evidence on the day surface.

A Missed occurrence leaves the board's open zones by design (ADR-0038), so
without a derived trace the user returns to a clean board with no story. The
evidence read derives, from the same occurrence rows, how many recent days a
recurring series closed quietly (``missed``) or still owes inside the grace
window (``owed``). There is no new status, table or score, and the board renders
one muted line where the item would have been.
"""

from datetime import UTC, date, datetime, timedelta

from app.core.time import today as today_helper
from app.domains.tasks.auto_skip import (
    EVIDENCE_WINDOW_DAYS,
    GRACE_DAYS,
    missed_evidence,
)
from app.domains.tasks.models import Task, TaskSeries
from app.domains.tasks.whiteboard import read_whiteboard

TODAY = date(2026, 10, 22)  # Thursday


async def _series(db, user, **fields) -> TaskSeries:
    defaults = {
        "user_id": user.id,
        "title": "Meditate",
        "freq": "daily",
        "interval": 1,
        "start_date": TODAY - timedelta(days=30),
    }
    defaults.update(fields)
    series = TaskSeries(**defaults)
    db.add(series)
    await db.flush()
    return series


async def _occurrence(db, user, series, day, *, status="scheduled", **fields) -> Task:
    task = Task(
        user_id=user.id,
        title=series.title,
        status=status,
        scheduled_date=day,
        series_id=series.id,
        **fields,
    )
    db.add(task)
    await db.flush()
    return task


async def test_a_system_closed_day_reads_as_missed_evidence(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    await _occurrence(
        db,
        user,
        series,
        TODAY - timedelta(days=3),
        status="skipped",
        auto_skipped_at=datetime.now(UTC),
    )

    [entry] = await missed_evidence(db, user.id, day=TODAY)

    assert entry.series_id == series.id
    assert entry.title == "Meditate"
    assert entry.missed == 1
    assert entry.owed == 0
    assert entry.last_missed_on == TODAY - timedelta(days=3)


async def test_an_unmarked_past_day_reads_as_owed_inside_the_grace(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    await _occurrence(db, user, series, TODAY - timedelta(days=1))

    [entry] = await missed_evidence(db, user.id, day=TODAY)

    assert (entry.missed, entry.owed) == (0, 1)
    assert entry.last_missed_on is None


async def test_a_user_skip_is_not_missed_evidence(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    await _occurrence(db, user, series, TODAY - timedelta(days=2), status="skipped")

    assert await missed_evidence(db, user.id, day=TODAY) == []


async def test_done_days_and_one_off_tasks_are_not_evidence(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    await _occurrence(db, user, series, TODAY - timedelta(days=1), status="done")
    # A one-off skipped task is not a recurring day.
    db.add(
        Task(
            user_id=user.id,
            title="One-off",
            status="skipped",
            scheduled_date=TODAY - timedelta(days=1),
            auto_skipped_at=datetime.now(UTC),
        )
    )
    await db.flush()

    assert await missed_evidence(db, user.id, day=TODAY) == []


async def test_a_soft_deleted_occurrence_is_not_evidence(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    row = await _occurrence(
        db,
        user,
        series,
        TODAY - timedelta(days=2),
        status="skipped",
        auto_skipped_at=datetime.now(UTC),
    )
    row.deleted_at = datetime.now(UTC)
    await db.flush()

    assert await missed_evidence(db, user.id, day=TODAY) == []


async def test_the_window_is_the_recent_week(db, sample_user):
    user = sample_user
    series = await _series(db, user)
    inside = TODAY - timedelta(days=EVIDENCE_WINDOW_DAYS - 1)
    outside = TODAY - timedelta(days=EVIDENCE_WINDOW_DAYS + 1)
    await _occurrence(db, user, series, inside, status="skipped", auto_skipped_at=datetime.now(UTC))
    await _occurrence(
        db, user, series, outside, status="skipped", auto_skipped_at=datetime.now(UTC)
    )

    [entry] = await missed_evidence(db, user.id, day=TODAY)
    assert entry.missed == 1
    assert entry.last_missed_on == inside


async def test_evidence_counts_days_and_is_scoped_to_the_owner(db, sample_user):
    from app.core.models import User

    other = User(email="evidence-other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    mine = await _series(db, sample_user)
    theirs = await _series(db, other, title="Not mine")
    for day in (TODAY - timedelta(days=4), TODAY - timedelta(days=3)):
        await _occurrence(
            db, sample_user, mine, day, status="skipped", auto_skipped_at=datetime.now(UTC)
        )
    await _occurrence(
        db,
        other,
        theirs,
        TODAY - timedelta(days=2),
        status="skipped",
        auto_skipped_at=datetime.now(UTC),
    )

    [entry] = await missed_evidence(db, sample_user.id, day=TODAY)
    assert (entry.title, entry.missed) == ("Meditate", 2)
    assert [item.title for item in await missed_evidence(db, other.id, day=TODAY)] == ["Not mine"]


async def test_the_board_read_carries_the_evidence_line(db, sample_user):
    """The board's own read embeds the derived evidence (no separate request)."""
    user = sample_user
    local_today = await today_helper(db, user.id)
    series = await _series(
        db,
        user,
        start_date=local_today - timedelta(days=GRACE_DAYS),
        materialized_through=local_today,
    )
    missed = await _occurrence(
        db,
        user,
        series,
        local_today - timedelta(days=GRACE_DAYS),
        status="skipped",
        auto_skipped_at=datetime.now(UTC),
    )

    board = await read_whiteboard(db, user.id, day=local_today)

    [entry] = board.evidence
    assert (entry.series_id, entry.missed, entry.owed) == (series.id, 1, 0)
    # A Missed row is closed, not an open card; only the evidence line carries it.
    assert board.zones.today == []
    assert board.counts.today == 0
    assert missed.id not in {card.task_id for card in board.zones.crossed_off}


async def test_a_clean_board_has_no_evidence(db, sample_user):
    user = sample_user
    local_today = await today_helper(db, user.id)
    series = await _series(db, user, start_date=local_today, materialized_through=local_today)
    row = await _occurrence(db, user, series, local_today, status="scheduled")

    board = await read_whiteboard(db, user.id, day=local_today)

    assert board.evidence == []
    assert [card.task_id for card in board.zones.today] == [row.id]
