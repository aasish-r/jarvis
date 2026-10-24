"""The day line (#199): one quiet, server-composed sentence about today.

The line is not a signal and not the digest. These tests pin the vocabulary it
may use (counts and one free window), the hide-at-zero rule, and that it never
turns into a question or a nag. Since ADR-0035 the counts come from the items'
own outcomes — done, or dropped via a cancelled block/skipped task.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.time import today as user_today
from app.domains.coaching.day_line import DayLineSegment, day_line
from app.domains.coaching.models import CoachingSignalState
from app.domains.gcal.models import GCalBusyDay, GCalConnection
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task
from app.domains.timetable.schemas import RoutineWindowIn
from app.domains.timetable.service import replace_timetable

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def _block(
    user_id: str,
    *,
    day: date = TODAY,
    hour: int = 9,
    minutes: int = 45,
    status: str = "planned",
    title: str = "Deep work",
    reason: str | None = None,
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title=title,
        block_type="focus",
        source="manual",
        starts_at=start.astimezone(UTC),
        ends_at=(start + timedelta(minutes=minutes)).astimezone(UTC),
        status=status,
        cancellation_reason=reason,
    )


def _task(user_id: str, *, day: date = TODAY, status: str = "skipped") -> Task:
    return Task(
        user_id=user_id,
        title="Write the report",
        status=status,
        scheduled_date=day,
        estimated_minutes=30,
    )


async def _declare(db, user_id: str, windows: list[RoutineWindowIn]) -> None:
    await replace_timetable(db, user_id, windows)


async def _seed_free_calendar(db, user_id: str, day: date) -> None:
    """A synced but empty calendar, so the timetable can answer ``ok``."""
    stamp = datetime.now(UTC).replace(tzinfo=None)
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    db.add(
        GCalBusyDay(
            user_id=user_id,
            local_date=day,
            timezone=str(IST),
            busy_seconds=0,
            event_count=0,
            synced_at=stamp,
        )
    )
    await db.flush()


async def _day_with_gestures(db, user_id: str) -> None:
    """Two done blocks, one dropped block, and a declared timetable with a gap."""
    done = [_block(user_id, hour=9, status="done"), _block(user_id, hour=11, status="done")]
    dropped = _block(user_id, hour=13, status="cancelled", reason="capacity")
    db.add_all([*done, dropped])
    await db.flush()
    await _declare(
        db,
        user_id,
        [
            RoutineWindowIn(
                kind="sleep", weekdays=list(range(7)), start_time=time(22, 30), duration_minutes=495
            ),
            RoutineWindowIn(
                kind="work", weekdays=list(range(7)), start_time=time(9), duration_minutes=360
            ),
        ],
    )
    await _seed_free_calendar(db, user_id, TODAY)


async def test_day_line_counts_gestures_and_names_the_free_window(db, sample_user):
    await _day_with_gestures(db, sample_user.id)

    line = await day_line(db, sample_user.id, today=TODAY)

    assert line is not None
    assert line.text == "2 done · 1 dropped · free 15:00–22:30"
    assert line.has_activity is True
    # The segments name each fact; the count is its value, never its kind.
    assert line.segments == (
        DayLineSegment(kind="done", text="2 done"),
        DayLineSegment(kind="dropped", text="1 dropped"),
        DayLineSegment(kind="free", text="free 15:00–22:30"),
    )


async def test_day_line_hides_entirely_at_zero(db, sample_user):
    assert await day_line(db, sample_user.id, today=TODAY) is None


async def test_day_line_counts_a_dropped_block(db, sample_user):
    today = await user_today(db, sample_user.id)
    block = _block(sample_user.id, day=today, status="cancelled", reason="no-longer-matters")
    db.add(block)
    await db.flush()

    line = await day_line(db, sample_user.id, today=today)

    assert line is not None
    assert line.text == "1 dropped"


async def test_day_line_counts_a_skipped_task_as_dropped(db, sample_user):
    today = await user_today(db, sample_user.id)
    db.add(_task(sample_user.id, day=today))
    await db.flush()

    line = await day_line(db, sample_user.id, today=today)

    assert line is not None
    assert line.text == "1 dropped"


async def test_day_line_never_asks_a_question_or_raises_a_signal(db, sample_user):
    await _day_with_gestures(db, sample_user.id)

    line = await day_line(db, sample_user.id, today=TODAY)

    assert line is not None
    assert "?" not in line.text
    # No signal state is written by a read surface.
    states = (
        (
            await db.execute(
                select(CoachingSignalState).where(CoachingSignalState.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert states == []


async def test_day_line_is_quiet_about_unresolved_work(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()

    assert await day_line(db, sample_user.id, today=TODAY) is None


async def test_day_line_only_reads_the_given_day(db, sample_user):
    db.add(_block(sample_user.id, day=TODAY + timedelta(days=1), status="done"))
    db.add(_block(sample_user.id, day=TODAY - timedelta(days=1), status="done"))
    await db.flush()

    assert await day_line(db, sample_user.id, today=TODAY) is None


async def test_day_line_survives_a_broken_calendar_read(db, sample_user, monkeypatch):
    async def _boom(*args, **kwargs):
        raise RuntimeError("calendar cache is gone")

    monkeypatch.setattr("app.domains.coaching.day_line.free_blocks", _boom)
    db.add(_block(sample_user.id, status="done"))
    await db.flush()

    assert await day_line(db, sample_user.id, today=TODAY) is None
