"""Free-block arithmetic for the declared timetable (#195).

Free blocks are declared windows minus cached calendar minus already-committed
planner blocks, and they are honest: a day whose calendar is not fresh returns
no free intervals at all.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domains.gcal.models import GCalBusyDay, GCalBusyInterval, GCalConnection
from app.domains.planner.models import TimeBlock
from app.domains.timetable import schedule, service
from app.domains.timetable.schemas import RoutineWindowIn

IST = ZoneInfo("Asia/Kolkata")
MONDAY = date(2026, 11, 9)
TUESDAY = MONDAY + timedelta(days=1)


# --- helpers -----------------------------------------------------------------


def _now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def _window(
    kind: str,
    weekdays: list[int],
    start_time: time,
    duration_minutes: int,
) -> RoutineWindowIn:
    return RoutineWindowIn(
        kind=kind,
        weekdays=weekdays,
        start_time=start_time,
        duration_minutes=duration_minutes,
    )


async def _declare(db, user_id: str, windows: list[RoutineWindowIn]) -> None:
    await service.replace_timetable(db, user_id, windows)


async def _seed_calendar(
    db,
    user_id: str,
    busy_by_day: dict[date, list[tuple[datetime, datetime]]],
    *,
    synced_at: datetime | None = None,
) -> None:
    """Write a fresh (or deliberately stale) #169 calendar cache for some days."""
    stamp = synced_at or _now_naive()
    db.add(
        GCalConnection(
            user_id=user_id,
            email="u@example.com",
            refresh_token_encrypted=b"encrypted",
            status="active",
            cache_synced_at=stamp,
        )
    )
    for local_date, intervals in busy_by_day.items():
        db.add(
            GCalBusyDay(
                user_id=user_id,
                local_date=local_date,
                timezone=str(IST),
                busy_seconds=sum(int((end - start).total_seconds()) for start, end in intervals),
                event_count=len(intervals),
                synced_at=stamp,
            )
        )
        for index, (start, end) in enumerate(intervals):
            db.add(
                GCalBusyInterval(
                    user_id=user_id,
                    local_date=local_date,
                    starts_at=_naive_utc(start),
                    ends_at=_naive_utc(end),
                    all_day=False,
                    source_calendar_id="primary",
                    source_event_id=f"evt-{local_date.isoformat()}-{index}",
                )
            )
    await db.flush()


def _add_committed_block(
    db,
    user_id: str,
    start: datetime,
    end: datetime,
    *,
    status: str = "planned",
) -> None:
    db.add(
        TimeBlock(
            user_id=user_id,
            title="Deep work",
            block_type="focus",
            source="manual",
            starts_at=start.astimezone(UTC),
            ends_at=end.astimezone(UTC),
            status=status,
        )
    )


def _free_pairs(day: service.FreeDay) -> list[tuple[datetime, datetime]]:
    return [(block.starts_at, block.ends_at) for block in day.free]


# --- arithmetic --------------------------------------------------------------


async def test_free_blocks_subtract_declared_calendar_and_committed(db, sample_user):
    await _declare(
        db,
        sample_user.id,
        [
            _window("sleep", list(range(7)), time(22, 30), 495),
            _window("work", [0, 1, 2, 3, 4], time(9), 480),
        ],
    )
    await _seed_calendar(db, sample_user.id, {MONDAY: [(_at(MONDAY, 7, 30), _at(MONDAY, 8, 30))]})
    _add_committed_block(db, sample_user.id, _at(MONDAY, 18), _at(MONDAY, 19))
    # A cancelled block is history, not committed time — it must not shrink free time.
    _add_committed_block(db, sample_user.id, _at(MONDAY, 20), _at(MONDAY, 21), status="cancelled")
    await db.flush()

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    day = result.days[0]
    assert day.status == "ok"
    assert day.calendar_status == "ok"
    assert _free_pairs(day) == [
        (_at(MONDAY, 6, 45), _at(MONDAY, 7, 30)),
        (_at(MONDAY, 8, 30), _at(MONDAY, 9)),
        (_at(MONDAY, 17), _at(MONDAY, 18)),
        (_at(MONDAY, 19), _at(MONDAY, 22, 30)),
    ]
    assert [block.minutes for block in day.free] == [45, 30, 60, 210]


async def test_declared_sleep_claims_the_next_morning(db, sample_user):
    await _declare(db, sample_user.id, [_window("sleep", list(range(7)), time(22), 540)])
    await _seed_calendar(db, sample_user.id, {TUESDAY: []})

    result = await service.free_blocks(db, sample_user.id, TUESDAY, days=1)

    day = result.days[0]
    assert day.status == "ok"
    # Monday's 22:00 + 9h window claims Tuesday 00:00–07:00.
    assert day.free[0].starts_at == _at(TUESDAY, 7)
    assert day.free[-1].ends_at == _at(TUESDAY, 22)
    assert day.declared_minutes == 540


async def test_tiny_gaps_are_not_offered(db, sample_user):
    await _declare(
        db,
        sample_user.id,
        [_window("sleep", list(range(7)), time(0), schedule.MINUTES_PER_DAY - 5)],
    )
    await _seed_calendar(db, sample_user.id, {MONDAY: []})

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    assert result.days[0].status == "ok"
    assert result.days[0].free == ()
    assert result.min_block_minutes == schedule.MIN_FREE_BLOCK_MINUTES


async def test_free_time_is_not_claimed_without_declared_windows(db, sample_user):
    await _seed_calendar(db, sample_user.id, {MONDAY: []})

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    day = result.days[0]
    assert day.status == "not_configured"
    assert day.free == ()
    # The draft-only layer is not the user's choice, so nothing is claimed.
    assert day.declared_minutes == 0


async def test_inferred_draft_does_not_configure_free_time(db, sample_user):
    from app.domains.sleep.models import SleepLog

    for offset in (2, 3, 4, 5, 6):
        db.add(
            SleepLog(
                user_id=sample_user.id,
                date=datetime.now(UTC).astimezone(IST).date() - timedelta(days=offset),
                bed_time=time(22, 30),
                wake_time=time(6, 45),
                status="confirmed",
            )
        )
    await db.flush()
    await service.seed_timetable(db, sample_user.id)
    await _seed_calendar(db, sample_user.id, {MONDAY: []})

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    assert result.days[0].status == "not_configured"
    assert result.days[0].free == ()


async def test_disconnected_calendar_makes_free_time_unknown(db, sample_user):
    await _declare(db, sample_user.id, [_window("sleep", list(range(7)), time(22, 30), 495)])

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    day = result.days[0]
    assert day.status == "calendar_unknown"
    assert day.calendar_status == "disconnected"
    assert day.free == ()


async def test_stale_calendar_makes_free_time_unknown(db, sample_user):
    await _declare(db, sample_user.id, [_window("sleep", list(range(7)), time(22, 30), 495)])
    await _seed_calendar(
        db,
        sample_user.id,
        {MONDAY: []},
        synced_at=_now_naive() - timedelta(hours=27),
    )

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    day = result.days[0]
    assert day.status == "calendar_stale"
    assert day.calendar_status == "stale"
    assert day.free == ()


async def test_free_blocks_are_tz_aware_local(db, sample_user):
    await _declare(db, sample_user.id, [_window("work", [0], time(9), 60)])
    await _seed_calendar(db, sample_user.id, {MONDAY: []})

    result = await service.free_blocks(db, sample_user.id, MONDAY, days=1)

    assert result.timezone == "Asia/Kolkata"
    assert result.days[0].free[0].starts_at.utcoffset() == timedelta(hours=5, minutes=30)


async def test_free_blocks_are_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other-free@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _declare(db, sample_user.id, [_window("work", [0], time(9), 60)])
    await _seed_calendar(db, sample_user.id, {MONDAY: []})

    result = await service.free_blocks(db, other.id, MONDAY, days=1)

    assert result.days[0].status == "not_configured"


async def test_free_block_range_is_bounded(db, sample_user):
    with pytest.raises(ValueError, match="1.."):
        await service.free_blocks(db, sample_user.id, MONDAY, days=0)
    with pytest.raises(ValueError, match="1.."):
        await service.free_blocks(db, sample_user.id, MONDAY, days=schedule.MAX_FREE_DAYS + 1)


# --- route -------------------------------------------------------------------


async def test_free_blocks_route_returns_a_local_week(client, db):
    registration = await client.post(
        "/api/auth/register",
        json={"email": "free-route@e.com", "password": "p", "name": "F"},
    )
    body = registration.json()
    headers = {"Authorization": f"Bearer {body['token']}"}
    user_id = body["user"]["id"]
    declared = await client.put(
        "/api/timetable",
        headers=headers,
        json={
            "windows": [
                {
                    "kind": "work",
                    "weekdays": [0, 1, 2, 3, 4],
                    "start_time": "09:00",
                    "duration_minutes": 480,
                }
            ]
        },
    )
    assert declared.status_code == 200, declared.text
    await _seed_calendar(db, user_id, {MONDAY: []})

    response = await client.get(
        "/api/timetable/free", headers=headers, params={"start": MONDAY.isoformat(), "days": 2}
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["timezone"] == "Asia/Kolkata"
    assert payload["min_block_minutes"] == schedule.MIN_FREE_BLOCK_MINUTES
    assert [day["local_date"] for day in payload["days"]] == [
        MONDAY.isoformat(),
        TUESDAY.isoformat(),
    ]
    assert payload["days"][0]["status"] == "ok"
    assert payload["days"][1]["status"] == "calendar_unknown"
    assert payload["days"][0]["free"][0]["minutes"] == 540
