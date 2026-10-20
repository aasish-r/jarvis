"""Declared-vs-inferred gap observation and its SIGNAL_READS registration (#195)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.domains.coaching.context import coach_context
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SIGNAL_READS
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import PRIORITY_PATTERN
from app.domains.sleep.models import SleepLog
from app.domains.timetable import service
from app.domains.timetable.schemas import RoutineWindowIn
from app.domains.timetable.signals import (
    MIN_GAP_NIGHTS,
    SLEEP_GAP_KIND,
    declared_vs_inferred_gap,
)

IST = ZoneInfo("Asia/Kolkata")


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _night(offset: int = 2) -> date:
    return _local_today() - timedelta(days=offset)


async def _seed_manual_sleep(
    db,
    user_id: str,
    *,
    bed: time = time(0, 15),
    wake: time = time(7, 30),
    nights: tuple[int, ...] = (2, 3, 4, 5, 6),
) -> None:
    for offset in nights:
        db.add(
            SleepLog(
                user_id=user_id,
                date=_night(offset),
                bed_time=bed,
                wake_time=wake,
                status="confirmed",
            )
        )
    await db.flush()


async def _declare_sleep(db, user_id: str, *, start: time = time(22, 30), duration: int = 495):
    return await service.replace_timetable(
        db,
        user_id,
        [
            RoutineWindowIn(
                kind="sleep",
                weekdays=list(range(7)),
                start_time=start,
                duration_minutes=duration,
            )
        ],
    )


# --- observation -------------------------------------------------------------


async def test_reports_the_shape_gap_with_its_count(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)  # inferred ~00:15–07:30
    await _declare_sleep(db, sample_user.id)  # declared 22:30–06:45

    observation = await declared_vs_inferred_gap(db, sample_user.id)

    assert observation is not None
    assert observation.kind == SLEEP_GAP_KIND
    assert observation.sample_size == 5
    assert observation.minimum == MIN_GAP_NIGHTS
    assert "22:30" in observation.statement
    assert "00:15" in observation.statement
    assert "5 nights" in observation.statement
    assert "every day" in observation.statement
    assert observation.question.startswith("Do you want to move")


async def test_no_observation_when_declared_matches_inference(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)  # ~00:15–07:30 (435 min)
    await _declare_sleep(db, sample_user.id, start=time(0, 15), duration=435)

    assert await declared_vs_inferred_gap(db, sample_user.id) is None


async def test_no_observation_below_the_deviation_threshold(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    # 30 minutes later than the inferred bed, under the 45-minute threshold.
    await _declare_sleep(db, sample_user.id, start=time(0, 45), duration=435)

    assert await declared_vs_inferred_gap(db, sample_user.id) is None


async def test_no_observation_with_too_few_nights(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id, nights=(2, 3, 4))
    await _declare_sleep(db, sample_user.id)

    assert await declared_vs_inferred_gap(db, sample_user.id) is None


async def test_no_observation_without_a_declared_sleep_window(db, sample_user):
    from app.domains.timetable.schemas import RoutineWindowIn

    await _seed_manual_sleep(db, sample_user.id)
    await service.replace_timetable(
        db,
        sample_user.id,
        [
            RoutineWindowIn(
                kind="work", weekdays=[0, 1, 2, 3, 4], start_time=time(9), duration_minutes=480
            )
        ],
    )

    assert await declared_vs_inferred_gap(db, sample_user.id) is None


async def test_no_observation_without_inference(db, sample_user):
    await _declare_sleep(db, sample_user.id)

    assert await declared_vs_inferred_gap(db, sample_user.id) is None


async def test_inferred_draft_is_not_a_declared_window(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id, bed=time(22, 30), wake=time(6, 45))
    seeded = await service.seed_timetable(db, sample_user.id)
    assert seeded.timetable.status == "draft_from_inference"

    # The draft came from the same inference, so even if it looked like a
    # declaration there is no gap to report — and inferred rows never count.
    assert await declared_vs_inferred_gap(db, sample_user.id) is None


# --- SIGNAL_READS registration ----------------------------------------------


async def test_gap_signal_is_selected_from_real_data(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    await _declare_sleep(db, sample_user.id)
    ctx = await coach_context(db, sample_user.id)

    selected = await select_signal(ctx)

    assert selected is not None
    assert selected.kind == SLEEP_GAP_KIND
    assert selected.priority == PRIORITY_PATTERN
    assert selected.sample_size == 5
    assert selected.minimum == MIN_GAP_NIGHTS
    assert selected.is_grounded is True
    state_rows = await db.execute(
        select(func.count())
        .select_from(CoachingSignalState)
        .where(CoachingSignalState.user_id == sample_user.id)
    )
    assert state_rows.scalar_one() == 1


def test_the_timetable_read_is_on_the_seam():
    # Other detectors register on the same seam (#178's reason mix); this pins
    # that the timetable adapter is in the declared tuple.
    assert "timetable_gap_read" in [read.__name__ for read in SIGNAL_READS]


async def test_signal_is_not_raised_without_a_timetable(db, sample_user):
    ctx = await coach_context(db, sample_user.id)

    assert await select_signal(ctx) is None
    state_rows = await db.execute(select(func.count()).select_from(CoachingSignalState))
    assert state_rows.scalar_one() == 0
