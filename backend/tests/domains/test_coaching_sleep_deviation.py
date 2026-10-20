"""The sleep-deviation signal (#198): inferred nights versus the declared window.

The coach notices the deviation with its count, asks why, and lets the day adapt;
it never states the inference chain. Only signal-eligible nights count, and no
declared sleep window means nothing to compare against.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domains.coaching.context import coach_context
from app.domains.coaching.reads import SIGNAL_READS, sleep_deviation_read
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import PRIORITY_PATTERN
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.models import UserSettings
from app.domains.sleep.models import SleepLog
from app.domains.sleep.signals import (
    MIN_DEV_NIGHTS,
    MIN_DEVIATION_MINUTES,
    SLEEP_DEVIATION_KIND,
    WINDOW_NIGHTS,
    sleep_deviation_observation,
)
from app.domains.timetable import service
from app.domains.timetable.schemas import RoutineWindowIn

IST = ZoneInfo("Asia/Kolkata")

# Declared: 22:30–06:45. The deviating nights start 23:50 and wake 07:05:
# start +80 minutes (> 60), end +20 minutes.
DECLARED_BED = time(22, 30)
DECLARED_DURATION = 495
LATE_BED = time(23, 50)
LATE_WAKE = time(7, 5)

# Seven nights are seeded so the read's five-night window is covered whichever
# side of local noon the test runs on (the night ending today only counts once
# its 12:00 end is in the past).
ALL_OFFSETS = (0, 1, 2, 3, 4, 5, 6)


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _night(offset: int) -> date:
    return _local_today() - timedelta(days=offset)


async def _seed_sleep(db, user_id: str, *, offsets, bed: time, wake: time) -> None:
    for offset in offsets:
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


async def _declare_sleep(db, user_id: str) -> None:
    await service.replace_timetable(
        db,
        user_id,
        [
            RoutineWindowIn(
                kind="sleep",
                weekdays=list(range(7)),
                start_time=DECLARED_BED,
                duration_minutes=DECLARED_DURATION,
            )
        ],
    )


async def _declared(db, user_id: str):
    return await service.declared_sleep_windows(db, user_id)


async def _ctx(db, user_id: str):
    return await coach_context(db, user_id)


# --- observation -------------------------------------------------------------


async def test_deviation_fires_at_three_of_five_and_states_the_count(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await _declare_sleep(db, sample_user.id)

    observation = await sleep_deviation_observation(
        db, sample_user.id, today=_local_today(), declared=await _declared(db, sample_user.id)
    )

    assert observation is not None
    assert observation.kind == SLEEP_DEVIATION_KIND
    assert observation.sample_size == 5
    assert observation.minimum == MIN_DEV_NIGHTS
    assert observation.deviating_nights == 5
    assert observation.average_shift_minutes == 80
    assert observation.statement == (
        "5 of the last 5 nights started about 1h20m later than your declared sleep window."
    )
    assert observation.question == "What's been different?"
    # The inference chain never appears in the user-facing wording.
    for leak in ("health_connect", "confidence", "device", "watch"):
        assert leak not in observation.statement.lower()


async def test_exactly_three_deviating_nights_is_enough(db, sample_user):
    # 2, 3 and 4 deviate; whichever five-night window the clock produces
    # contains exactly three of them.
    await _seed_sleep(db, sample_user.id, offsets=(2, 3, 4), bed=LATE_BED, wake=LATE_WAKE)
    await _seed_sleep(db, sample_user.id, offsets=(0, 1, 5, 6), bed=DECLARED_BED, wake=time(6, 45))
    await _declare_sleep(db, sample_user.id)

    observation = await sleep_deviation_observation(
        db, sample_user.id, today=_local_today(), declared=await _declared(db, sample_user.id)
    )

    assert observation is not None
    assert observation.deviating_nights == 3
    assert observation.statement.startswith("3 of the last 5 nights")


async def test_two_deviating_nights_is_not_a_pattern(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=(3, 4), bed=LATE_BED, wake=LATE_WAKE)
    await _seed_sleep(
        db, sample_user.id, offsets=(0, 1, 2, 5, 6), bed=DECLARED_BED, wake=time(6, 45)
    )
    await _declare_sleep(db, sample_user.id)

    assert (
        await sleep_deviation_observation(
            db,
            sample_user.id,
            today=_local_today(),
            declared=await _declared(db, sample_user.id),
        )
        is None
    )


async def test_an_early_shift_is_stated_with_its_direction(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=time(21, 10), wake=time(5, 25))
    await _declare_sleep(db, sample_user.id)

    observation = await sleep_deviation_observation(
        db, sample_user.id, today=_local_today(), declared=await _declared(db, sample_user.id)
    )

    assert observation is not None
    assert observation.average_shift_minutes == -80
    assert "1h20m earlier than" in observation.statement


async def test_a_fifty_minute_shift_is_inside_the_threshold(db, sample_user):
    # 23:20 is 50 minutes later: no edge crosses the strict 60-minute floor.
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=time(23, 20), wake=time(7, 25))
    await _declare_sleep(db, sample_user.id)

    assert (
        await sleep_deviation_observation(
            db,
            sample_user.id,
            today=_local_today(),
            declared=await _declared(db, sample_user.id),
        )
        is None
    )


async def test_no_observation_without_a_declared_sleep_window(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await service.replace_timetable(
        db,
        sample_user.id,
        [
            RoutineWindowIn(
                kind="work",
                weekdays=[0, 1, 2, 3, 4],
                start_time=time(9),
                duration_minutes=480,
            )
        ],
    )

    assert await _declared(db, sample_user.id) == ()
    assert (
        await sleep_deviation_observation(
            db,
            sample_user.id,
            today=_local_today(),
            declared=await _declared(db, sample_user.id),
        )
        is None
    )


async def test_an_inferred_draft_is_not_a_declared_benchmark(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    seeded = await service.seed_timetable(db, sample_user.id)
    assert seeded.timetable.status == "draft_from_inference"

    assert await _declared(db, sample_user.id) == ()


async def test_no_observation_without_sleep_evidence(db, sample_user):
    await _declare_sleep(db, sample_user.id)

    assert (
        await sleep_deviation_observation(
            db,
            sample_user.id,
            today=_local_today(),
            declared=await _declared(db, sample_user.id),
        )
        is None
    )


# --- consent and framework integration ---------------------------------------


async def test_is_silent_without_activity_health_consent(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await _declare_sleep(db, sample_user.id)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "activity_health": False},
        )
    )
    await db.flush()

    assert await sleep_deviation_read(await _ctx(db, sample_user.id)) == ()


async def test_is_silent_without_calendar_timetable_consent(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await _declare_sleep(db, sample_user.id)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "calendar_timetable": False},
        )
    )
    await db.flush()

    assert await sleep_deviation_read(await _ctx(db, sample_user.id)) == ()


async def test_read_returns_the_observation_when_both_families_are_on(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await _declare_sleep(db, sample_user.id)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "activity_health": True},
        )
    )
    await db.flush()

    signals = await sleep_deviation_read(await _ctx(db, sample_user.id))

    assert len(signals) == 1
    signal = signals[0]
    assert signal.kind == SLEEP_DEVIATION_KIND
    assert signal.priority == PRIORITY_PATTERN
    assert signal.sample_size == 5
    assert signal.minimum == MIN_DEV_NIGHTS
    # Ref-less so the 14-day pattern cooldown is the same identity every turn;
    # a per-day ref would re-raise the same week's pattern daily.
    assert (signal.ref_type, signal.ref_id) == (None, None)
    assert signal.due_at is None


async def test_deviation_is_selected_through_the_framework(db, sample_user):
    await _seed_sleep(db, sample_user.id, offsets=ALL_OFFSETS, bed=LATE_BED, wake=LATE_WAKE)
    await _declare_sleep(db, sample_user.id)
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "activity_health": True},
        )
    )
    await db.flush()

    # The #195 gap read is a separate detector over the same evidence and sorts
    # ahead of this one (ref-less, so its due date is unset); isolate the read
    # under test here rather than asserting which of the two wins the turn.
    selected = await select_signal(await _ctx(db, sample_user.id), reads=(sleep_deviation_read,))

    assert selected is not None
    assert selected.kind == SLEEP_DEVIATION_KIND
    assert selected.is_grounded is True


def test_the_sleep_read_is_on_the_seam():
    assert "sleep_deviation_read" in [read.__name__ for read in SIGNAL_READS]


def test_thresholds_are_the_ones_the_issue_set():
    assert MIN_DEVIATION_MINUTES == 60
    assert MIN_DEV_NIGHTS == 3
    assert WINDOW_NIGHTS == 5
