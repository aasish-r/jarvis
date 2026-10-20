"""Cached busy/free rollup tests (#169) — DB behaviour, no live network.

Every Google-bound call goes through the ``mock_gcal_client`` boundary fixture,
so these tests exercise the cache's persistence, idempotency, timezone handling
and honest-degradation contract without a network call.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.core.models import User
from app.domains.gcal import busy, service
from app.domains.gcal.client import GCalReauthRequired
from app.domains.gcal.models import GCalBusyDay, GCalBusyInterval, GCalConnection

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 5, 22)
WINDOW_DAYS = busy.DEFAULT_PAST_DAYS + busy.DEFAULT_FUTURE_DAYS + 1


@pytest.fixture(autouse=True)
def _stable_jwt_secret(monkeypatch):
    from app.config import settings
    from app.domains.gcal import crypto

    monkeypatch.setattr(
        settings,
        "jwt_secret",
        "test-jwt-secret-for-gcal-busy-tests-must-be-long-enough",
    )
    crypto._gcal_fernet.cache_clear()
    yield
    crypto._gcal_fernet.cache_clear()


# --- fixtures / helpers ------------------------------------------------------


async def _connect(db, user, mock_gcal_client) -> GCalConnection:
    mock_gcal_client.exchange_code.return_value = SimpleNamespace(
        refresh_token="1//busy-test", token=None
    )
    mock_gcal_client.list_calendars_raw.return_value = [
        {"id": "primary", "summary": "primary", "primary": True, "accessRole": "owner"}
    ]
    return await service.connect(db, user.id, code="4/0fake")


def _timed_event(
    event_id: str,
    start_ist: datetime,
    end_ist: datetime,
    *,
    summary: str = "SECRET EVENT TITLE",
    status: str = "confirmed",
) -> dict:
    """A raw Google events.list item in the shape the normalizer consumes."""
    return {
        "id": event_id,
        "status": status,
        "summary": summary,
        "start": {"dateTime": start_ist.isoformat()},
        "end": {"dateTime": end_ist.isoformat()},
    }


def _all_day_event(event_id: str, start: date, end_exclusive: date) -> dict:
    return {
        "id": event_id,
        "status": "confirmed",
        "summary": "SECRET ALL DAY",
        "start": {"date": start.isoformat()},
        "end": {"date": end_exclusive.isoformat()},
    }


def _at_ist(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


async def _busy_day(db, user_id: str, d: date) -> GCalBusyDay:
    return (
        await db.execute(
            select(GCalBusyDay).where(GCalBusyDay.user_id == user_id, GCalBusyDay.local_date == d)
        )
    ).scalar_one()


async def _intervals(db, user_id: str, d: date) -> list[GCalBusyInterval]:
    rows = await db.execute(
        select(GCalBusyInterval)
        .where(
            GCalBusyInterval.user_id == user_id,
            GCalBusyInterval.local_date == d,
        )
        .order_by(GCalBusyInterval.starts_at)
    )
    return list(rows.scalars().all())


# --- persistence -------------------------------------------------------------


@pytest.mark.asyncio
async def test_sync_persists_daily_busy_rollup_without_calendar_content(
    db, sample_user, mock_gcal_client
):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
        _timed_event("evt-b", _at_ist(TODAY, 14), _at_ist(TODAY, 15)),
    ]

    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.status is busy.BusySyncStatus.synced
    assert result.days_synced == WINDOW_DAYS
    assert result.intervals_synced == 2

    day = await _busy_day(db, sample_user.id, TODAY)
    assert day.timezone == "Asia/Kolkata"
    assert day.busy_seconds == 7200
    assert day.event_count == 2
    assert day.synced_at is not None

    rows = await _intervals(db, sample_user.id, TODAY)
    assert [row.source_event_id for row in rows] == ["evt-a", "evt-b"]
    # 10:00 IST is 04:30 UTC and storage is naive UTC.
    assert rows[0].starts_at == datetime(2026, 5, 22, 4, 30)
    assert rows[0].ends_at == datetime(2026, 5, 22, 5, 30)
    assert rows[0].all_day is False

    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    assert conn.cache_synced_at is not None
    assert conn.cache_sync_error is None

    # No title/summary/description columns exist on the cache tables at all.
    for model in (GCalBusyDay, GCalBusyInterval):
        column_names = set(model.__table__.columns.keys())
        assert not column_names & {"summary", "title", "description", "notes"}

    # An empty day in the window still gets a row: "free", not "unknown".
    other_day = await _busy_day(db, sample_user.id, TODAY + timedelta(days=1))
    assert other_day.busy_seconds == 0
    assert other_day.event_count == 0


@pytest.mark.asyncio
async def test_sync_is_idempotent_per_day(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
        _timed_event("evt-b", _at_ist(TODAY, 11), _at_ist(TODAY, 13)),
    ]

    first = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    day_after_first = await _busy_day(db, sample_user.id, TODAY)
    intervals_after_first = [
        (row.source_calendar_id, row.source_event_id, row.starts_at, row.ends_at)
        for row in await _intervals(db, sample_user.id, TODAY)
    ]

    second = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    day_after_second = await _busy_day(db, sample_user.id, TODAY)
    intervals_after_second = [
        (row.source_calendar_id, row.source_event_id, row.starts_at, row.ends_at)
        for row in await _intervals(db, sample_user.id, TODAY)
    ]

    assert first.days_synced == second.days_synced == WINDOW_DAYS
    assert first.intervals_synced == second.intervals_synced == 2
    # 10:00-11:00 and 11:00-13:00 are adjacent, so the union is 3h.
    assert day_after_first.busy_seconds == day_after_second.busy_seconds == 10800
    assert intervals_after_first == intervals_after_second
    total_rows = (
        await db.execute(
            select(func.count())
            .select_from(GCalBusyInterval)
            .where(GCalBusyInterval.user_id == sample_user.id)
        )
    ).scalar_one()
    assert total_rows == 2


@pytest.mark.asyncio
async def test_resync_replaces_the_day_rows(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    # Next sync: the first meeting is gone, a second one moved in.
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11), status="cancelled"),
        _timed_event("evt-b", _at_ist(TODAY, 15), _at_ist(TODAY, 17)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    rows = await _intervals(db, sample_user.id, TODAY)
    assert [row.source_event_id for row in rows] == ["evt-b"]
    assert (await _busy_day(db, sample_user.id, TODAY)).busy_seconds == 7200


# --- clipping / timezone / rollup arithmetic ---------------------------------


@pytest.mark.asyncio
async def test_cross_midnight_event_clips_to_each_local_day(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("late", _at_ist(TODAY, 22), _at_ist(TODAY + timedelta(days=1), 1)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    first_day = await _intervals(db, sample_user.id, TODAY)
    second_day = await _intervals(db, sample_user.id, TODAY + timedelta(days=1))
    assert len(first_day) == 1
    assert first_day[0].starts_at == datetime(2026, 5, 22, 16, 30)  # 22:00 IST
    assert first_day[0].ends_at == datetime(2026, 5, 22, 18, 30)  # 24:00 IST
    assert len(second_day) == 1
    assert second_day[0].starts_at == datetime(2026, 5, 22, 18, 30)
    assert second_day[0].ends_at == datetime(2026, 5, 22, 19, 30)  # 01:00 IST next day
    assert (await _busy_day(db, sample_user.id, TODAY)).busy_seconds == 7200
    assert (await _busy_day(db, sample_user.id, TODAY + timedelta(days=1))).busy_seconds == 3600


@pytest.mark.asyncio
async def test_utc_evening_event_buckets_into_next_local_day(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    # 18:30 UTC == 00:00 IST on the following day.
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event(
            "utc-evening",
            datetime(2026, 5, 22, 18, 30, tzinfo=UTC),
            datetime(2026, 5, 22, 19, 30, tzinfo=UTC),
        ),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    next_day = TODAY + timedelta(days=1)
    assert await _intervals(db, sample_user.id, TODAY) == []
    rows = await _intervals(db, sample_user.id, next_day)
    assert len(rows) == 1
    assert rows[0].starts_at == datetime(2026, 5, 22, 18, 30)
    assert (await _busy_day(db, sample_user.id, next_day)).busy_seconds == 3600


@pytest.mark.asyncio
async def test_all_day_event_uses_exclusive_end_and_covers_whole_days(
    db, sample_user, mock_gcal_client
):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _all_day_event("holiday", TODAY, TODAY + timedelta(days=2)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    for offset in (0, 1):
        d = TODAY + timedelta(days=offset)
        rows = await _intervals(db, sample_user.id, d)
        assert len(rows) == 1
        assert rows[0].all_day is True
        assert (await _busy_day(db, sample_user.id, d)).busy_seconds == 86400
    # end is exclusive: the third day is free.
    third = TODAY + timedelta(days=2)
    assert await _intervals(db, sample_user.id, third) == []
    assert (await _busy_day(db, sample_user.id, third)).busy_seconds == 0


@pytest.mark.asyncio
async def test_overlapping_events_busy_seconds_is_union(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("a", _at_ist(TODAY, 10), _at_ist(TODAY, 12)),
        _timed_event("b", _at_ist(TODAY, 11), _at_ist(TODAY, 13)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    day = await _busy_day(db, sample_user.id, TODAY)
    # 10:00-13:00 covered once; the 11:00-12:00 overlap is not counted twice.
    assert day.busy_seconds == 10800
    assert day.event_count == 2
    assert len(await _intervals(db, sample_user.id, TODAY)) == 2


@pytest.mark.asyncio
async def test_zero_length_event_is_dropped(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("zero", _at_ist(TODAY, 10), _at_ist(TODAY, 10)),
    ]
    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.intervals_synced == 0
    day = await _busy_day(db, sample_user.id, TODAY)
    assert day.busy_seconds == 0
    assert day.event_count == 0


@pytest.mark.asyncio
async def test_duplicate_event_delivery_is_deduped(db, sample_user, mock_gcal_client):
    """The cache identity is unique per day; a duplicate response must not crash."""
    await _connect(db, sample_user, mock_gcal_client)
    duplicate = _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11))
    mock_gcal_client.list_events_in_range.return_value = [duplicate, dict(duplicate)]

    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.intervals_synced == 1
    day = await _busy_day(db, sample_user.id, TODAY)
    assert day.busy_seconds == 3600
    assert day.event_count == 1
    assert len(await _intervals(db, sample_user.id, TODAY)) == 1


# --- the read seam -----------------------------------------------------------


@pytest.mark.asyncio
async def test_read_uses_cache_only_and_returns_local_intervals(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    mock_gcal_client.list_events_in_range.reset_mock()
    day = await service.read_busy_for_day(db, sample_user.id, TODAY)

    mock_gcal_client.list_events_in_range.assert_not_called()
    assert day.status is busy.BusyDayStatus.ok
    assert day.is_fresh is True
    assert day.busy_seconds == 3600
    assert day.synced_at is not None
    assert len(day.intervals) == 1
    interval = day.intervals[0]
    assert interval.starts_at.tzinfo is not None
    assert interval.starts_at.utcoffset() == timedelta(hours=5, minutes=30)
    assert interval.starts_at == _at_ist(TODAY, 10)
    assert interval.ends_at == _at_ist(TODAY, 11)
    assert interval.source_event_id == "evt-a"


@pytest.mark.asyncio
async def test_read_is_unknown_when_never_synced(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)

    day = await service.read_busy_for_day(db, sample_user.id, TODAY)

    assert day.status is busy.BusyDayStatus.unknown
    assert day.is_fresh is False
    assert day.intervals == ()
    assert day.busy_seconds == 0


@pytest.mark.asyncio
async def test_read_is_unknown_outside_the_sync_window(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = []
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    before = TODAY - timedelta(days=busy.DEFAULT_PAST_DAYS + 1)
    after = TODAY + timedelta(days=busy.DEFAULT_FUTURE_DAYS + 1)
    assert (await service.read_busy_for_day(db, sample_user.id, before)).status is (
        busy.BusyDayStatus.unknown
    )
    assert (await service.read_busy_for_day(db, sample_user.id, after)).status is (
        busy.BusyDayStatus.unknown
    )


@pytest.mark.asyncio
async def test_read_is_disconnected_without_a_connection(db, sample_user):
    day = await service.read_busy_for_day(db, sample_user.id, TODAY)

    assert day.status is busy.BusyDayStatus.disconnected
    assert day.is_fresh is False
    assert day.intervals == ()


@pytest.mark.asyncio
async def test_read_is_reauth_required_when_the_token_broke(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    conn.status = "reauth_required"
    await db.flush()

    day = await service.read_busy_for_day(db, sample_user.id, TODAY)
    assert day.status is busy.BusyDayStatus.reauth_required
    assert day.intervals == ()
    # The cached rows survive; they are just not served as known.
    assert len(await _intervals(db, sample_user.id, TODAY)) == 1


@pytest.mark.asyncio
async def test_read_is_stale_after_the_freshness_window(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    conn.cache_synced_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=27)
    await db.flush()

    day = await service.read_busy_for_day(db, sample_user.id, TODAY)
    assert day.status is busy.BusyDayStatus.stale
    assert day.is_fresh is False
    # Stale data is still returned so a caller can use it with a caveat.
    assert len(day.intervals) == 1


@pytest.mark.asyncio
async def test_read_is_unknown_after_a_timezone_change(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = []
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    sample_user.timezone = "UTC"
    await db.flush()

    day = await service.read_busy_for_day(db, sample_user.id, TODAY)
    assert day.status is busy.BusyDayStatus.unknown


# --- failure + staleness -----------------------------------------------------


@pytest.mark.asyncio
async def test_sync_failure_keeps_cache_and_records_the_error(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    synced_at = conn.cache_synced_at

    mock_gcal_client.list_events_in_range.side_effect = RuntimeError("upstream exploded")
    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.status is busy.BusySyncStatus.failed
    assert "upstream exploded" in (result.error or "")
    assert conn.cache_sync_error is not None and "upstream exploded" in conn.cache_sync_error
    # The last success is untouched: the old cache is kept, not replaced by emptiness.
    assert conn.cache_synced_at == synced_at
    assert len(await _intervals(db, sample_user.id, TODAY)) == 1

    # Once the last success ages out, the read degrades from ok -> stale.
    day = await service.read_busy_for_day(db, sample_user.id, TODAY)
    assert day.status is busy.BusyDayStatus.ok
    assert day.last_error is not None
    conn.cache_synced_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=27)
    await db.flush()
    assert (await service.read_busy_for_day(db, sample_user.id, TODAY)).status is (
        busy.BusyDayStatus.stale
    )


@pytest.mark.asyncio
async def test_sync_flips_to_reauth_on_a_dead_token(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.side_effect = GCalReauthRequired("invalid_grant")

    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.status is busy.BusySyncStatus.failed
    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    assert conn.status == "reauth_required"
    day = await service.read_busy_for_day(db, sample_user.id, TODAY)
    assert day.status is busy.BusyDayStatus.reauth_required


@pytest.mark.asyncio
async def test_sync_is_a_no_op_when_disconnected_or_inactive(db, sample_user, mock_gcal_client):
    disconnected = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    assert disconnected.status is busy.BusySyncStatus.disconnected
    mock_gcal_client.list_events_in_range.assert_not_called()

    await _connect(db, sample_user, mock_gcal_client)
    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    conn.status = "reauth_required"
    await db.flush()
    inactive = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    assert inactive.status is busy.BusySyncStatus.inactive
    mock_gcal_client.list_events_in_range.assert_not_called()


@pytest.mark.asyncio
async def test_no_selected_calendars_is_unknown_not_free(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    await service.set_selected_calendars(db, sample_user.id, [])

    result = await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    assert result.status is busy.BusySyncStatus.no_calendars
    assert (
        await db.execute(
            select(func.count())
            .select_from(GCalBusyDay)
            .where(GCalBusyDay.user_id == sample_user.id)
        )
    ).scalar_one() == 0
    assert (await service.read_busy_for_day(db, sample_user.id, TODAY)).status is (
        busy.BusyDayStatus.unknown
    )


# --- invalidation ------------------------------------------------------------


@pytest.mark.asyncio
async def test_disconnect_clears_the_cache(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = []
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)
    assert (await db.execute(select(func.count()).select_from(GCalBusyDay))).scalar_one() > 0

    await service.disconnect(db, sample_user.id)

    assert (await db.execute(select(func.count()).select_from(GCalBusyDay))).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(GCalBusyInterval))).scalar_one() == 0
    assert (await service.read_busy_for_day(db, sample_user.id, TODAY)).status is (
        busy.BusyDayStatus.disconnected
    )


@pytest.mark.asyncio
async def test_reconnect_clears_the_previous_cache(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    await _connect(db, sample_user, mock_gcal_client)

    assert (await db.execute(select(func.count()).select_from(GCalBusyDay))).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(GCalBusyInterval))).scalar_one() == 0


@pytest.mark.asyncio
async def test_selection_change_clears_the_cache(db, sample_user, mock_gcal_client):
    await _connect(db, sample_user, mock_gcal_client)
    mock_gcal_client.list_events_in_range.return_value = [
        _timed_event("evt-a", _at_ist(TODAY, 10), _at_ist(TODAY, 11)),
    ]
    await service.sync_busy_for_user(db, sample_user.id, local_date=TODAY)

    await service.set_selected_calendars(db, sample_user.id, ["primary"])

    assert (await db.execute(select(func.count()).select_from(GCalBusyDay))).scalar_one() == 0
    conn = (
        await db.execute(select(GCalConnection).where(GCalConnection.user_id == sample_user.id))
    ).scalar_one()
    assert conn.cache_synced_at is None
    assert (await service.read_busy_for_day(db, sample_user.id, TODAY)).status is (
        busy.BusyDayStatus.unknown
    )


# --- retention + scheduled sweep --------------------------------------------


@pytest.mark.asyncio
async def test_retention_purges_only_expired_days(db, sample_user):
    old_day = TODAY - timedelta(days=busy.RETENTION_DAYS + 1)
    kept_day = TODAY - timedelta(days=busy.RETENTION_DAYS - 1)
    db.add_all(
        [
            GCalBusyDay(
                user_id=sample_user.id,
                local_date=old_day,
                timezone="Asia/Kolkata",
                busy_seconds=60,
                event_count=1,
            ),
            GCalBusyDay(
                user_id=sample_user.id,
                local_date=kept_day,
                timezone="Asia/Kolkata",
                busy_seconds=60,
                event_count=1,
            ),
            GCalBusyInterval(
                user_id=sample_user.id,
                local_date=old_day,
                starts_at=datetime(2026, 1, 1, 0, 0),
                ends_at=datetime(2026, 1, 1, 0, 1),
                all_day=False,
                source_calendar_id="primary",
                source_event_id="old",
            ),
        ]
    )
    await db.flush()

    removed = await service.purge_expired_busy_cache(db, sample_user.id, TODAY)

    assert removed == 2
    remaining = list(
        (await db.execute(select(GCalBusyDay).where(GCalBusyDay.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert [row.local_date for row in remaining] == [kept_day]
    assert (await db.execute(select(func.count()).select_from(GCalBusyInterval))).scalar_one() == 0


@pytest.mark.asyncio
async def test_sync_all_connections_continues_after_one_user_fails(
    db, sample_user, mock_gcal_client
):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _connect(db, sample_user, mock_gcal_client)
    await _connect(db, other, mock_gcal_client)

    calls = {"n": 0}

    def _side_effect(service_, calendar_id, start_utc, end_utc):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first user broke")
        return []

    mock_gcal_client.list_events_in_range.side_effect = _side_effect

    await service.sync_all_connections(db)

    conns = {row.user_id: row for row in (await db.execute(select(GCalConnection))).scalars().all()}
    # One user failed, one succeeded — the job did not abort after the failure.
    assert conns[sample_user.id].cache_sync_error is not None
    assert conns[other.id].cache_synced_at is not None
    assert conns[other.id].cache_sync_error is None


def test_busy_policy_constants_are_pinned():
    """The window/retention/staleness numbers are a documented contract."""
    assert busy.DEFAULT_PAST_DAYS == 7
    assert busy.DEFAULT_FUTURE_DAYS == 21
    assert busy.RETENTION_DAYS == 90
    assert timedelta(hours=26) == busy.STALE_AFTER


def test_busy_day_status_is_explicit_about_unknown_versus_free():
    assert busy.BusyDay(local_date=TODAY, status=busy.BusyDayStatus.unknown).is_fresh is False
    day = busy.BusyDay(
        local_date=TODAY,
        status=busy.BusyDayStatus.ok,
        intervals=(),
        busy_seconds=0,
    )
    assert day.is_fresh is True
    assert day.intervals == ()
