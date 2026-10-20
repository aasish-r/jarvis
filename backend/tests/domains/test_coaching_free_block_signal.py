"""The free-block offer (#197): an interval the declared arithmetic says is free.

An offer may only name a time the declared timetable actually leaves free, on a
day whose cached calendar is fresh. Inference-only structure, an unknown or
stale calendar, a short gap and an interval that has already started all stay
silent.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domains.coaching.context import coach_context
from app.domains.coaching.reads import free_block_read
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import PRIORITY_PATTERN
from app.domains.gcal.models import GCalBusyDay, GCalConnection
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.models import UserSettings
from app.domains.sleep.models import SleepLog
from app.domains.timetable import service
from app.domains.timetable.schemas import RoutineWindowIn
from app.domains.timetable.signals import (
    FREE_BLOCK_HORIZON_DAYS,
    FREE_BLOCK_KIND,
    MIN_FREE_BLOCK_MINUTES,
    free_block_offer,
)

IST = ZoneInfo("Asia/Kolkata")


# --- helpers -----------------------------------------------------------------


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    """A local instant; hour 24 means the following midnight."""
    return datetime.combine(day, time(0), tzinfo=IST) + timedelta(hours=hour, minutes=minute)


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def _window(kind: str, weekdays: list[int], start_time: time, duration_minutes: int):
    return RoutineWindowIn(
        kind=kind,
        weekdays=weekdays,
        start_time=start_time,
        duration_minutes=duration_minutes,
    )


async def _declare(db, user_id: str, windows: list[RoutineWindowIn]) -> None:
    await service.replace_timetable(db, user_id, windows)


async def _seed_calendar(db, user_id: str, days: list[date], *, fresh: bool = True) -> None:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    if not fresh:
        stamp -= timedelta(hours=27)
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    for local_date in days:
        db.add(
            GCalBusyDay(
                user_id=user_id,
                local_date=local_date,
                timezone=str(IST),
                busy_seconds=0,
                event_count=0,
                synced_at=stamp,
            )
        )
    await db.flush()


def _committed_block(db, user_id: str, start: datetime, end: datetime) -> None:
    db.add(
        TimeBlock(
            user_id=user_id,
            title="Deep work",
            block_type="focus",
            source="manual",
            starts_at=start.astimezone(UTC),
            ends_at=end.astimezone(UTC),
            status="planned",
        )
    )


# --- the offer ---------------------------------------------------------------


async def test_offer_names_the_declared_free_window(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(
        db,
        sample_user.id,
        [_window("work", [today.weekday()], time(0), 20 * 60)],
    )
    await _seed_calendar(db, sample_user.id, [today])

    observation = await free_block_offer(db, sample_user.id, today=today)

    assert observation is not None
    assert observation.kind == FREE_BLOCK_KIND
    assert observation.statement.endswith("is free 20:00–24:00.")
    assert observation.question == "Want to use it, or leave it open?"
    assert observation.starts_at == _at(today, 20)
    assert observation.ends_at == _at(today, 24)
    assert observation.sample_size == 1
    assert observation.minimum == 1
    assert observation.ref_date == today


async def test_offer_about_tomorrow_says_so(db, sample_user):
    tomorrow = _local_today() + timedelta(days=1)
    await _declare(
        db,
        sample_user.id,
        [_window("work", [tomorrow.weekday()], time(0), 20 * 60)],
    )
    await _seed_calendar(db, sample_user.id, [tomorrow])

    observation = await free_block_offer(db, sample_user.id)

    assert observation is not None
    assert observation.statement == "Tomorrow is free 20:00–24:00."
    assert observation.sample_size == 1


async def test_committed_planner_block_shrinks_the_offer(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(
        db,
        sample_user.id,
        [_window("work", [today.weekday()], time(0), 17 * 60)],
    )
    _committed_block(db, sample_user.id, _at(today, 17), _at(today, 21))
    await _seed_calendar(db, sample_user.id, [today])
    await db.flush()

    observation = await free_block_offer(db, sample_user.id, today=today)

    assert observation is not None
    assert observation.statement.endswith("is free 21:00–24:00.")
    assert observation.starts_at == _at(today, 21)


async def test_exception_day_offers_the_freed_day(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(
        db,
        sample_user.id,
        [_window("work", [today.weekday()], time(9), 8 * 60)],
    )
    await service.add_exception(db, sample_user.id, starts_on=today, ends_on=today, kind="holiday")
    await _seed_calendar(db, sample_user.id, [today])

    observation = await free_block_offer(db, sample_user.id, today=today)

    assert observation is not None
    assert observation.statement.endswith("is free 00:00–24:00.")


# --- silence -----------------------------------------------------------------


async def test_no_offer_from_a_stale_calendar(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(db, sample_user.id, [_window("work", [today.weekday()], time(0), 20 * 60)])
    await _seed_calendar(db, sample_user.id, [today], fresh=False)

    assert await free_block_offer(db, sample_user.id, today=today) is None


async def test_no_offer_without_a_calendar(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(db, sample_user.id, [_window("work", [today.weekday()], time(0), 20 * 60)])

    assert await free_block_offer(db, sample_user.id, today=today) is None


async def test_no_offer_from_inference_only_structure(db, sample_user):
    # A seeded draft plus sleep evidence is not the user's declared decision.
    for offset in (2, 3, 4, 5, 6):
        db.add(
            SleepLog(
                user_id=sample_user.id,
                date=_local_today() - timedelta(days=offset),
                bed_time=time(22, 30),
                wake_time=time(6, 45),
                status="confirmed",
            )
        )
    await db.flush()
    await service.seed_timetable(db, sample_user.id)
    today = _local_today() + timedelta(days=2)
    await _seed_calendar(db, sample_user.id, [today])

    assert await free_block_offer(db, sample_user.id, today=today) is None


async def test_no_offer_when_no_block_reaches_the_minimum(db, sample_user):
    today = _local_today() + timedelta(days=2)
    # 23h30m of work leaves a 30-minute gap: below MIN_FREE_BLOCK_MINUTES.
    await _declare(
        db,
        sample_user.id,
        [_window("work", [today.weekday()], time(0), 23 * 60 + 30)],
    )
    await _seed_calendar(db, sample_user.id, [today])

    assert await free_block_offer(db, sample_user.id, today=today) is None


async def test_no_offer_about_time_that_already_started(db, sample_user):
    yesterday = _local_today() - timedelta(days=1)
    await _declare(
        db,
        sample_user.id,
        [_window("work", [yesterday.weekday()], time(0), 20 * 60)],
    )
    await _seed_calendar(db, sample_user.id, [yesterday])

    # The arithmetic leaves yesterday 20:00–24:00 free, but "want to use it?"
    # about a block that has already ended is not an offer.
    assert await free_block_offer(db, sample_user.id, today=yesterday) is None


async def test_horizon_is_two_days(db, sample_user):
    assert FREE_BLOCK_HORIZON_DAYS == 2
    assert MIN_FREE_BLOCK_MINUTES == 60


# --- consent and framework integration ---------------------------------------


async def _ctx(db, user_id: str):
    return await coach_context(db, user_id)


async def test_free_block_read_is_silent_without_calendar_consent(db, sample_user):
    today = _local_today() + timedelta(days=2)
    await _declare(db, sample_user.id, [_window("work", [today.weekday()], time(0), 20 * 60)])
    await _seed_calendar(db, sample_user.id, [today])
    db.add(
        UserSettings(
            user_id=sample_user.id,
            coach_sources={**DEFAULT_COACH_SOURCES, "calendar_timetable": False},
        )
    )
    await db.flush()

    assert await free_block_read(await _ctx(db, sample_user.id)) == ()


async def test_free_block_read_returns_the_offer_when_allowed(db, sample_user):
    tomorrow = _local_today() + timedelta(days=1)
    await _declare(db, sample_user.id, [_window("work", [tomorrow.weekday()], time(0), 20 * 60)])
    await _seed_calendar(db, sample_user.id, [tomorrow])

    signals = await free_block_read(await _ctx(db, sample_user.id))

    assert len(signals) == 1
    signal = signals[0]
    assert signal.kind == FREE_BLOCK_KIND
    assert signal.priority == PRIORITY_PATTERN
    assert signal.statement == "Tomorrow is free 20:00–24:00."
    assert signal.sample_size == 1
    assert signal.minimum == 1
    assert (signal.ref_type, signal.ref_id) == ("date", _local_today().isoformat())
    assert signal.due_at == _local_today()


async def test_free_block_offer_is_selected_through_the_framework(db, sample_user):
    tomorrow = _local_today() + timedelta(days=1)
    await _declare(db, sample_user.id, [_window("work", [tomorrow.weekday()], time(0), 20 * 60)])
    await _seed_calendar(db, sample_user.id, [tomorrow])

    selected = await select_signal(await _ctx(db, sample_user.id))

    assert selected is not None
    assert selected.kind == FREE_BLOCK_KIND
    assert selected.is_grounded is True
