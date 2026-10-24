"""First observation detector (#180): planner history, gates, local-time evidence.

The first observation is the coach's first contact (Ruling 15): one deterministic
observation from the user's own planner history, with its evidence stated. These
tests pin the grounding threshold, the hide-at-zero rule, the consent/push-level
gates and ADR-0008 local-time bucketing.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domains.coaching.first_run import (
    FIRST_OBSERVATION_KIND,
    FIRST_OBSERVATION_MIN_BLOCKS,
    first_observation,
)
from app.domains.planner.models import TimeBlock
from app.domains.settings.models import UserSettings
from app.domains.settings.service import get_or_create, update_settings

IST = ZoneInfo("Asia/Kolkata")
UTC_ZONE = ZoneInfo("UTC")
# Fixed "today" so the 7-completed-day window is deterministic.
TODAY = date(2026, 10, 20)


def _block(
    user_id: str,
    *,
    days_ago: int,
    hour: int,
    minute: int = 0,
    tz: ZoneInfo = IST,
    block_type: str = "focus",
    status: str = "done",
) -> TimeBlock:
    local_start = datetime.combine(TODAY - timedelta(days=days_ago), time(hour, minute))
    starts_at = local_start.replace(tzinfo=tz).astimezone(UTC)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type=block_type,
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=45),
        status=status,
    )


async def _set_push_level(db, user_id: str, level: int) -> None:
    settings = await get_or_create(db, user_id)
    settings.push_level = level
    await db.flush()


async def _set_consent(db, user_id: str, **families: bool) -> None:
    settings = await get_or_create(db, user_id)
    await update_settings(db, settings, {"coach_sources": families})


def test_threshold_constants_are_the_spec_values():
    assert FIRST_OBSERVATION_MIN_BLOCKS == 3
    assert FIRST_OBSERVATION_KIND == "first_observation"


async def test_grounded_observation_reports_counts_and_time_of_day(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
            _block(sample_user.id, days_ago=4, hour=16, status="cancelled"),
        ]
    )
    await db.flush()

    signal = await first_observation(db, sample_user.id, today=TODAY)

    assert signal is not None
    assert signal.kind == FIRST_OBSERVATION_KIND
    assert signal.sample_size == 3
    assert signal.minimum == FIRST_OBSERVATION_MIN_BLOCKS
    assert signal.ref_type is None and signal.ref_id is None
    assert "3 focus and task blocks" in signal.statement
    assert "1 was finished" in signal.statement
    assert "2 were cancelled" in signal.statement
    assert "2 of the 2 cancellations started after 14:00" in signal.statement
    assert signal.question


async def test_zero_data_is_silent(db, sample_user):
    assert await first_observation(db, sample_user.id, today=TODAY) is None


async def test_fewer_than_three_finished_blocks_is_silent(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
        ]
    )
    await db.flush()

    assert await first_observation(db, sample_user.id, today=TODAY) is None


async def test_an_unfinished_week_is_not_a_first_observation(db, sample_user):
    db.add_all([_block(sample_user.id, days_ago=day, hour=10) for day in (1, 2, 3)])
    await db.flush()

    assert await first_observation(db, sample_user.id, today=TODAY) is None


async def test_planned_blocks_do_not_count_but_cancelled_ones_do(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=10, status="done"),
            _block(sample_user.id, days_ago=3, hour=10, status="cancelled"),
            _block(sample_user.id, days_ago=4, hour=10, status="planned"),
            _block(sample_user.id, days_ago=5, hour=10, status="planned"),
        ]
    )
    await db.flush()

    signal = await first_observation(db, sample_user.id, today=TODAY)
    assert signal is not None
    assert signal.sample_size == 3
    assert "1 was cancelled" in signal.statement


async def test_blocks_outside_the_seven_completed_days_do_not_count(db, sample_user):
    # Today's block is still in flight; a block from 8 local days ago is outside
    # the seven completed days.
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=10, status="done"),
            _block(sample_user.id, days_ago=8, hour=10, status="done"),
            _block(sample_user.id, days_ago=0, hour=9, status="done"),
        ]
    )
    await db.flush()

    assert await first_observation(db, sample_user.id, today=TODAY) is None


async def test_calendar_timetable_consent_off_hides_the_observation(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
            _block(sample_user.id, days_ago=3, hour=15, status="cancelled"),
        ]
    )
    await db.flush()

    await _set_consent(db, sample_user.id, calendar_timetable=False)

    assert await first_observation(db, sample_user.id, today=TODAY) is None


async def test_push_level_one_hides_the_observation(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
            _block(sample_user.id, days_ago=3, hour=15, status="cancelled"),
        ]
    )
    await db.flush()

    await _set_push_level(db, sample_user.id, 1)
    assert await first_observation(db, sample_user.id, today=TODAY) is None

    await _set_push_level(db, sample_user.id, 2)
    assert await first_observation(db, sample_user.id, today=TODAY) is not None


async def test_time_of_day_is_bucketed_in_the_users_local_clock(db, sample_user):
    # 10:30 and 16:30 UTC are both after 14:00 in IST (16:00 / 22:00).
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, minute=30, tz=UTC_ZONE, status="cancelled"),
            _block(sample_user.id, days_ago=2, hour=16, minute=30, tz=UTC_ZONE, status="cancelled"),
            _block(sample_user.id, days_ago=3, hour=9, tz=UTC_ZONE, status="done"),
        ]
    )
    await db.flush()

    ist_signal = await first_observation(db, sample_user.id, today=TODAY)
    assert ist_signal is not None
    assert "2 of the 2 cancellations started after 14:00" in ist_signal.statement

    # The same stored instants are before 14:00 for a UTC user (only one is after).
    sample_user.timezone = "UTC"
    await db.flush()
    utc_signal = await first_observation(db, sample_user.id, today=TODAY)
    assert utc_signal is not None
    assert "after 14:00" not in utc_signal.statement


async def test_question_strength_follows_push_level(db, sample_user):
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
            _block(sample_user.id, days_ago=3, hour=15, status="cancelled"),
        ]
    )
    await db.flush()

    await _set_push_level(db, sample_user.id, 2)
    gentle = await first_observation(db, sample_user.id, today=TODAY)
    await _set_push_level(db, sample_user.id, 4)
    direct = await first_observation(db, sample_user.id, today=TODAY)

    assert gentle is not None and direct is not None
    assert gentle.question != direct.question


async def test_settings_row_defaults_are_used_for_gates(db, sample_user):
    """A user with no explicit settings rows still has the conservative gates."""
    db.add_all(
        [
            _block(sample_user.id, days_ago=1, hour=10, status="done"),
            _block(sample_user.id, days_ago=2, hour=15, status="cancelled"),
            _block(sample_user.id, days_ago=3, hour=15, status="cancelled"),
        ]
    )
    await db.flush()

    signal = await first_observation(db, sample_user.id, today=TODAY)
    assert signal is not None
    settings = (
        await db.execute(
            UserSettings.__table__.select().where(UserSettings.user_id == sample_user.id)
        )
    ).first()
    assert settings is not None
