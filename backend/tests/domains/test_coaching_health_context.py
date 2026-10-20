"""Health and period context as one question (#187, Ruling 17).

The coach may read health and sleep; it may not act on them without asking. The
detector notices a period overlap or a short-sleep cluster among the user's last
misses, states the count and asks — nothing else. These tests pin the consent
gates (no read at all when either family is off), the question shape, the
absence of any plan change or disposition write, and the framework integration.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.domains.coaching import health_context as health_context_module
from app.domains.coaching.context import coach_context
from app.domains.coaching.disposition_models import CoachingDisposition
from app.domains.coaching.health_context import (
    HEALTH_CONTEXT_KIND,
    HEALTH_CONTEXT_MINIMUM,
    PERIOD_QUESTION,
    SHORT_SLEEP_MINUTES,
    SHORT_SLEEP_QUESTION,
    health_context_observation,
)
from app.domains.coaching.models import CoachingSignalState
from app.domains.coaching.reads import SIGNAL_READS, health_context_read
from app.domains.coaching.service import select_signal
from app.domains.coaching.signals import PRIORITY_PATTERN
from app.domains.health.models import MenstrualCycle
from app.domains.planner.models import TimeBlock
from app.domains.settings.consent import DEFAULT_COACH_SOURCES
from app.domains.settings.models import UserSettings
from app.domains.sleep.models import SleepLog

IST = ZoneInfo("Asia/Kolkata")

# The night ending on local day D belongs to D. These are the two shapes the
# detector names: under six hours and ordinary.
SHORT_BED = time(23, 30)
SHORT_WAKE = time(4, 30)
NORMAL_BED = time(23, 0)
NORMAL_WAKE = time(6, 30)

# Safe offsets: the night ending on D only counts once its 12:00 end is past.
MISS_OFFSETS = (1, 2, 3)


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _day(offset: int) -> date:
    return _local_today() - timedelta(days=offset)


def _local(day: date, hour: int = 10) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=IST).astimezone(UTC)


async def _consent(db, user_id: str, **overrides: bool) -> None:
    """Enable both off-by-default families, plus any test override."""
    sources = {**DEFAULT_COACH_SOURCES, "activity_health": True, "cycle": True, **overrides}
    db.add(UserSettings(user_id=user_id, coach_sources=sources))
    await db.flush()


def _miss(user_id: str, day: date, *, title: str = "Deep work") -> TimeBlock:
    start = _local(day)
    return TimeBlock(
        user_id=user_id,
        title=title,
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=45),
        status="missed",
    )


async def _misses(db, user_id: str, days: tuple[date, ...]) -> list[TimeBlock]:
    blocks = [_miss(user_id, day) for day in days]
    for block in blocks:
        db.add(block)
    await db.flush()
    return blocks


async def _period(db, user_id: str, start: date, end: date | None = None) -> None:
    db.add(
        MenstrualCycle(
            user_id=user_id,
            source_record_id=f"cycle-{start.isoformat()}",
            start_date=start,
            end_date=end if end is not None else start,
        )
    )
    await db.flush()


async def _sleep(db, user_id: str, offsets: tuple[int, ...], *, bed: time, wake: time) -> None:
    for offset in offsets:
        db.add(
            SleepLog(
                user_id=user_id,
                date=_day(offset),
                bed_time=bed,
                wake_time=wake,
                status="confirmed",
            )
        )
    await db.flush()


def _no_health_read(*_args, **_kwargs):
    raise AssertionError("a switched-off consent family must not read health or sleep data")


# --- the observation ---------------------------------------------------------


@pytest.mark.asyncio
async def test_misses_on_period_days_become_one_question(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _period(db, sample_user.id, start=days[1], end=days[0])

    signal = await health_context_observation(db, sample_user.id, today=_local_today())

    assert signal is not None
    assert signal.kind == HEALTH_CONTEXT_KIND
    assert signal.priority == PRIORITY_PATTERN
    assert signal.sample_size == 3
    assert signal.minimum == HEALTH_CONTEXT_MINIMUM
    assert signal.statement == ("2 of your last 3 misses landed on a day your period was recorded.")
    assert signal.question == PERIOD_QUESTION
    assert signal.question.endswith("?")
    # Ref-less: the week's pattern is one condition, not one per day.
    assert (signal.ref_type, signal.ref_id, signal.due_at) == (None, None, None)


@pytest.mark.asyncio
async def test_a_single_miss_on_a_period_day_is_not_a_pattern(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _period(db, sample_user.id, start=days[0])

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_short_sleep_nights_are_stated_with_their_count(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _sleep(
        db, sample_user.id, (MISS_OFFSETS[0], MISS_OFFSETS[1]), bed=SHORT_BED, wake=SHORT_WAKE
    )

    signal = await health_context_observation(db, sample_user.id, today=_local_today())

    assert signal is not None
    assert signal.statement == (
        "2 of your last 3 misses landed on nights with under 6 hours' sleep."
    )
    assert signal.question == SHORT_SLEEP_QUESTION
    assert "health_connect" not in signal.statement.lower()
    assert "device" not in signal.statement.lower()
    assert "confidence" not in signal.statement.lower()


@pytest.mark.asyncio
async def test_ordinary_sleep_nights_are_silent(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _sleep(db, sample_user.id, MISS_OFFSETS, bed=NORMAL_BED, wake=NORMAL_WAKE)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_period_context_wins_when_both_are_true(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _period(db, sample_user.id, start=days[1], end=days[0])
    await _sleep(db, sample_user.id, MISS_OFFSETS, bed=SHORT_BED, wake=SHORT_WAKE)

    signal = await health_context_observation(db, sample_user.id, today=_local_today())

    assert signal is not None
    assert signal.question == PERIOD_QUESTION


@pytest.mark.asyncio
async def test_no_misses_means_nothing_to_ask(db, sample_user):
    await _consent(db, sample_user.id)
    await _period(db, sample_user.id, start=_day(2), end=_day(1))
    await _sleep(db, sample_user.id, MISS_OFFSETS, bed=SHORT_BED, wake=SHORT_WAKE)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_the_observation_is_a_question_and_changes_no_plan(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    blocks = await _misses(db, sample_user.id, tuple(days))
    await _period(db, sample_user.id, start=days[1], end=days[0])

    signal = await health_context_observation(db, sample_user.id, today=_local_today())

    assert signal is not None
    assert signal.question.strip().endswith("?")
    # Ruling 17: notice and ask, never propose the plan change.
    for verb in ("move", "reschedule", "cancel", "drop", "take a rest day"):
        assert verb not in signal.statement.lower()
        assert verb not in signal.question.lower()
    # A read writes nothing: no disposition, no signal-state row, no status flip.
    dispositions = await db.scalar(select(func.count()).select_from(CoachingDisposition))
    states = await db.scalar(select(func.count()).select_from(CoachingSignalState))
    assert dispositions == 0
    assert states == 0
    for block in blocks:
        await db.refresh(block)
        assert block.status == "missed"


# --- consent -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_without_activity_health_consent_no_health_read_happens(db, sample_user, monkeypatch):
    await _consent(db, sample_user.id, activity_health=False)
    await _misses(db, sample_user.id, tuple(_day(offset) for offset in MISS_OFFSETS))
    await _period(db, sample_user.id, start=_day(3), end=_day(1))
    monkeypatch.setattr(health_context_module, "period_overlap", _no_health_read)
    monkeypatch.setattr(health_context_module, "read_sleep_inference", _no_health_read)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_without_cycle_consent_no_health_read_happens(db, sample_user, monkeypatch):
    await _consent(db, sample_user.id, cycle=False)
    await _misses(db, sample_user.id, tuple(_day(offset) for offset in MISS_OFFSETS))
    monkeypatch.setattr(health_context_module, "period_overlap", _no_health_read)
    monkeypatch.setattr(health_context_module, "read_sleep_inference", _no_health_read)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None
    assert await health_context_read(await coach_context(db, sample_user.id)) == ()


@pytest.mark.asyncio
async def test_without_planner_consent_no_health_read_happens(db, sample_user, monkeypatch):
    await _consent(db, sample_user.id, calendar_timetable=False)
    monkeypatch.setattr(health_context_module, "period_overlap", _no_health_read)
    monkeypatch.setattr(health_context_module, "read_sleep_inference", _no_health_read)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_consent_defaults_off_so_a_fresh_user_reads_nothing(db, sample_user):
    await _misses(db, sample_user.id, tuple(_day(offset) for offset in MISS_OFFSETS))
    await _period(db, sample_user.id, start=_day(3), end=_day(1))

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


@pytest.mark.asyncio
async def test_another_users_context_is_not_read(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _consent(db, other.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, other.id, tuple(days))
    await _period(db, other.id, start=days[1], end=days[0])
    await _consent(db, sample_user.id)

    assert await health_context_observation(db, sample_user.id, today=_local_today()) is None


# --- framework ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_read_integrates_through_select_signal(db, sample_user):
    await _consent(db, sample_user.id)
    days = [_day(offset) for offset in MISS_OFFSETS]
    await _misses(db, sample_user.id, tuple(days))
    await _period(db, sample_user.id, start=days[1], end=days[0])

    selected = await select_signal(
        await coach_context(db, sample_user.id), reads=(health_context_read,)
    )

    assert selected is not None
    assert selected.kind == HEALTH_CONTEXT_KIND
    assert selected.is_grounded is True


def test_the_read_is_on_the_seam():
    assert "health_context_read" in [read.__name__ for read in SIGNAL_READS]


def test_the_thresholds_are_the_ones_the_issue_set():
    assert HEALTH_CONTEXT_MINIMUM == 2
    assert SHORT_SLEEP_MINUTES == 360
