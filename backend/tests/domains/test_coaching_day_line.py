"""The day line (#199): one quiet, server-composed sentence about today.

The line is not a signal and not the digest. These tests pin the vocabulary it
may use (counts and one free window), the hide-at-zero rule, and that it never
turns into a question or a nag.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.time import today as user_today
from app.domains.coaching import dispositions
from app.domains.coaching.day_line import DayLineSegment, day_line
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.gcal.models import GCalBusyDay, GCalConnection
from app.domains.planner.models import TimeBlock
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


async def _day_with_resolutions(db, user_id: str) -> None:
    """Two done blocks, one moved block, and a declared timetable with a gap."""
    done = [_block(user_id, hour=9), _block(user_id, hour=11)]
    moved = _block(user_id, hour=13, status="missed")
    db.add_all([*done, moved])
    await db.flush()
    for block in done:
        await dispositions.set_disposition(
            db, user_id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
        )
    await dispositions.set_disposition(
        db, user_id, ref_type="time_block", ref_id=moved.id, status="moved", reason="capacity"
    )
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


async def test_day_line_counts_resolutions_and_names_the_free_window(db, sample_user):
    await _day_with_resolutions(db, sample_user.id)

    line = await day_line(db, sample_user.id, today=TODAY)

    assert line is not None
    assert line.text == "2 done · 1 moved · free 15:00–22:30"
    assert line.has_activity is True
    # The segments name each fact; the count is its value, never its kind.
    assert line.segments == (
        DayLineSegment(kind="done", text="2 done"),
        DayLineSegment(kind="moved", text="1 moved"),
        DayLineSegment(kind="free", text="free 15:00–22:30"),
    )


async def test_day_line_hides_entirely_at_zero(db, sample_user):
    assert await day_line(db, sample_user.id, today=TODAY) is None


async def test_day_line_counts_a_drop(db, sample_user):
    # A dropped block leaves the planner's day list when it is cancelled, so the
    # count comes from its disposition's resolution_day.
    today = await user_today(db, sample_user.id)
    block = _block(sample_user.id, day=today)
    db.add(block)
    await db.flush()
    await dispositions.set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="dropped",
        reason="no-longer-matters",
    )

    line = await day_line(db, sample_user.id, today=today)

    assert line is not None
    assert line.text == "1 dropped"


async def test_a_real_move_counts_moved_on_the_source_day(db, sample_user):
    """The move belongs to the day it was made on; the destination day is plan."""
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    tomorrow = TODAY + timedelta(days=1)

    await dispositions.set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=block.id,
        status="moved",
        reason=None,
        day=TODAY,
        destination={
            "starts_at": _local(tomorrow, 11),
            "ends_at": _local(tomorrow, 11, 45),
        },
    )

    source = await day_line(db, sample_user.id, today=TODAY)
    assert source is not None
    assert source.text == "1 moved"
    # The destination day has ordinary unresolved plan, not a moved count.
    assert await day_line(db, sample_user.id, today=tomorrow) is None


async def test_day_line_never_asks_a_question_or_raises_a_signal(db, sample_user):
    await _day_with_resolutions(db, sample_user.id)

    line = await day_line(db, sample_user.id, today=TODAY)

    assert line is not None
    assert "?" not in line.text
    # No signal state is written by a read surface.
    rows = (
        (
            await db.execute(
                select(CoachingDisposition).where(CoachingDisposition.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 3


async def test_day_line_is_quiet_about_unresolved_work(db, sample_user):
    db.add(_block(sample_user.id, status="missed"))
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
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()
    await dispositions.set_disposition(
        db, sample_user.id, ref_type="time_block", ref_id=block.id, status="done", reason="no-cue"
    )

    assert await day_line(db, sample_user.id, today=TODAY) is None
