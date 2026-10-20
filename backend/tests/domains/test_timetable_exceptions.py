"""Timetable exceptions: typed dated ranges where the declared week does not apply (#196).

An exception pauses the declared windows for its inclusive range — all four
kinds do — while the calendar still counts as busy, so a holiday makes free time
larger and never fabricates a window the arithmetic did not return.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.effects import current_effects, drain_effects
from app.domains.gcal.models import GCalBusyDay, GCalConnection
from app.domains.timetable import schedule, service
from app.domains.timetable.schemas import RoutineWindowIn

IST = ZoneInfo("Asia/Kolkata")

MONDAY = date(2026, 11, 9)
TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = TUESDAY + timedelta(days=1)
KINDS = ("holiday", "travel", "sick", "other")


# --- helpers -----------------------------------------------------------------


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    """A local instant; hour 24 means the following midnight."""
    return datetime.combine(day, time(0), tzinfo=IST) + timedelta(hours=hour, minutes=minute)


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


async def _declare_work_weekday(db, user_id: str) -> None:
    await service.replace_timetable(
        db, user_id, [_window("work", [MONDAY.weekday()], time(9), 480)]
    )


async def _seed_calendar(db, user_id: str, days: list[date]) -> None:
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


async def _free_day(db, user_id: str, day: date) -> service.FreeDay:
    result = await service.free_blocks(db, user_id, day, days=1)
    return result.days[0]


# --- each kind pauses the declared structure ---------------------------------


@pytest.mark.parametrize("kind", KINDS)
async def test_every_exception_kind_removes_the_declared_windows(db, sample_user, kind):
    await _declare_work_weekday(db, sample_user.id)
    await _seed_calendar(db, sample_user.id, [MONDAY])

    before = await _free_day(db, sample_user.id, MONDAY)
    assert before.status == "ok"
    assert before.exception is None
    assert before.declared_minutes == 480
    assert [(block.starts_at, block.ends_at) for block in before.free] == [
        (_at(MONDAY, 0), _at(MONDAY, 9)),
        (_at(MONDAY, 17), _at(MONDAY, 24)),
    ]

    await service.add_exception(
        db,
        sample_user.id,
        starts_on=MONDAY,
        ends_on=MONDAY,
        kind=kind,
    )

    after = await _free_day(db, sample_user.id, MONDAY)
    assert after.exception == kind
    assert after.declared_minutes == 0
    assert [(block.starts_at, block.ends_at) for block in after.free] == [
        (_at(MONDAY, 0), _at(MONDAY, 24))
    ]


async def test_range_is_inclusive_and_bounded_to_its_days(db, sample_user):
    await _declare_work_weekday(db, sample_user.id)
    await _seed_calendar(db, sample_user.id, [MONDAY, TUESDAY, WEDNESDAY])
    await service.add_exception(
        db,
        sample_user.id,
        starts_on=MONDAY,
        ends_on=TUESDAY,
        kind="travel",
        note="Train to Pune",
    )

    monday = await _free_day(db, sample_user.id, MONDAY)
    tuesday = await _free_day(db, sample_user.id, TUESDAY)
    wednesday = await _free_day(db, sample_user.id, WEDNESDAY)

    assert (monday.exception, monday.declared_minutes) == ("travel", 0)
    assert (tuesday.exception, tuesday.declared_minutes) == ("travel", 0)
    assert (wednesday.exception, wednesday.declared_minutes) == (None, 0)
    # Wednesday is not covered by the work window at all, but it is still an
    # ordinary day: the exception did not leak past its end date.
    assert wednesday.status == "ok"


async def test_exception_also_drops_the_previous_nights_spill(db, sample_user):
    await service.replace_timetable(
        db,
        sample_user.id,
        [_window("sleep", [MONDAY.weekday()], time(22), 540)],  # Mon 22:00 → Tue 07:00
    )
    await _seed_calendar(db, sample_user.id, [TUESDAY])

    before = await _free_day(db, sample_user.id, TUESDAY)
    assert before.declared_minutes == 420
    assert before.free[0].starts_at == _at(TUESDAY, 7)

    await service.add_exception(db, sample_user.id, starts_on=TUESDAY, ends_on=TUESDAY, kind="sick")

    after = await _free_day(db, sample_user.id, TUESDAY)
    assert after.declared_minutes == 0
    assert after.free[0].starts_at == _at(TUESDAY, 0)
    assert after.free[0].minutes == 24 * 60


async def test_free_time_still_requires_a_fresh_calendar_on_an_exception_day(db, sample_user):
    await _declare_work_weekday(db, sample_user.id)
    await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday"
    )

    day = await _free_day(db, sample_user.id, MONDAY)

    assert day.status == "calendar_unknown"
    assert day.exception == "holiday"
    assert day.free == ()


async def test_exception_is_not_visible_to_another_user(db, sample_user):
    from app.core.models import User

    other = User(email="other-exc@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _declare_work_weekday(db, sample_user.id)
    await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday"
    )

    assert await service.list_exceptions(db, other.id) == []
    assert await service.list_exceptions(db, sample_user.id, on=MONDAY) != []


# --- validation --------------------------------------------------------------


async def test_overlapping_ranges_are_rejected(db, sample_user):
    await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=WEDNESDAY, kind="travel"
    )

    with pytest.raises(ValueError, match="already covers"):
        await service.add_exception(
            db,
            sample_user.id,
            starts_on=WEDNESDAY,
            ends_on=WEDNESDAY + timedelta(days=1),
            kind="sick",
        )
    # Adjacent ranges do not overlap.
    adjacent = await service.add_exception(
        db,
        sample_user.id,
        starts_on=WEDNESDAY + timedelta(days=1),
        ends_on=WEDNESDAY + timedelta(days=2),
        kind="sick",
    )
    assert adjacent.kind == "sick"


async def test_backwards_range_is_rejected(db, sample_user):
    with pytest.raises(ValueError, match="ends_on must not be before starts_on"):
        await service.add_exception(
            db, sample_user.id, starts_on=TUESDAY, ends_on=MONDAY, kind="travel"
        )


async def test_too_long_range_is_rejected(db, sample_user):
    with pytest.raises(ValueError, match="at most 60 days"):
        await service.add_exception(
            db,
            sample_user.id,
            starts_on=MONDAY,
            ends_on=MONDAY + timedelta(days=schedule.MAX_EXCEPTION_DAYS),
            kind="travel",
        )
    # Exactly the maximum is allowed.
    longest = await service.add_exception(
        db,
        sample_user.id,
        starts_on=MONDAY,
        ends_on=MONDAY + timedelta(days=schedule.MAX_EXCEPTION_DAYS - 1),
        kind="travel",
    )
    assert schedule.exception_days(longest.starts_on, longest.ends_on) == 60


async def test_unknown_kind_is_rejected(db, sample_user):
    with pytest.raises(ValueError, match="unknown exception kind"):
        await service.add_exception(
            db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="vacation"
        )


async def test_update_validates_the_merged_range(db, sample_user):
    first = await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday", note="Diwali"
    )
    second = await service.add_exception(
        db, sample_user.id, starts_on=WEDNESDAY, ends_on=WEDNESDAY, kind="sick"
    )

    with pytest.raises(ValueError, match="already covers"):
        await service.update_exception(db, sample_user.id, first.id, {"ends_on": WEDNESDAY})
    with pytest.raises(ValueError, match="ends_on must not be before starts_on"):
        await service.update_exception(
            db, sample_user.id, second.id, {"starts_on": TUESDAY, "ends_on": MONDAY}
        )

    updated = await service.update_exception(
        db, sample_user.id, first.id, {"ends_on": TUESDAY, "note": None}
    )
    assert (updated.ends_on, updated.note) == (TUESDAY, None)


async def test_delete_restores_the_declared_structure(db, sample_user):
    await _declare_work_weekday(db, sample_user.id)
    await _seed_calendar(db, sample_user.id, [MONDAY])
    row = await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday"
    )

    await service.delete_exception(db, sample_user.id, row.id)

    assert await service.list_exceptions(db, sample_user.id) == []
    day = await _free_day(db, sample_user.id, MONDAY)
    assert day.exception is None
    assert day.declared_minutes == 480


async def test_exception_writes_declare_the_timetable_effect(db, sample_user):
    drain_effects()
    row = await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday"
    )
    assert "timetable" in current_effects()

    drain_effects()
    await service.update_exception(db, sample_user.id, row.id, {"kind": "travel"})
    assert "timetable" in current_effects()

    drain_effects()
    await service.delete_exception(db, sample_user.id, row.id)
    assert "timetable" in current_effects()


async def test_list_filters_by_day(db, sample_user):
    await service.add_exception(
        db, sample_user.id, starts_on=MONDAY, ends_on=TUESDAY, kind="travel"
    )
    await service.add_exception(
        db, sample_user.id, starts_on=WEDNESDAY, ends_on=WEDNESDAY, kind="sick"
    )

    covering = await service.list_exceptions(db, sample_user.id, on=TUESDAY)
    assert [row.kind for row in covering] == ["travel"]
    assert await service.list_exceptions(db, sample_user.id, on=WEDNESDAY + timedelta(days=5)) == []


# --- HTTP surface ------------------------------------------------------------


async def _auth_headers(client, email: str) -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": "p", "name": "T"}
    )
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_exception_routes_round_trip(client, db):
    headers, user_id = await _auth_headers(client, "exceptions@e.com")

    assert (await client.get("/api/timetable/exceptions", headers=headers)).json() == []

    created = await client.post(
        "/api/timetable/exceptions",
        headers=headers,
        json={
            "starts_on": MONDAY.isoformat(),
            "ends_on": TUESDAY.isoformat(),
            "kind": "holiday",
            "note": "Diwali",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["kind"], body["note"], body["starts_on"], body["ends_on"]) == (
        "holiday",
        "Diwali",
        MONDAY.isoformat(),
        TUESDAY.isoformat(),
    )

    listed = await client.get(
        "/api/timetable/exceptions", headers=headers, params={"on": TUESDAY.isoformat()}
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [body["id"]]

    patched = await client.patch(
        f"/api/timetable/exceptions/{body['id']}",
        headers=headers,
        json={"kind": "travel", "note": None},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["kind"] == "travel"
    assert patched.json()["note"] is None

    deleted = await client.delete(f"/api/timetable/exceptions/{body['id']}", headers=headers)
    assert deleted.status_code == 204
    remaining = await client.get("/api/timetable/exceptions", headers=headers)
    assert remaining.json() == []

    missing = await client.delete(f"/api/timetable/exceptions/{body['id']}", headers=headers)
    assert missing.status_code == 404


async def test_exception_routes_reject_invalid_ranges(client):
    headers, _ = await _auth_headers(client, "exceptions-invalid@e.com")

    backwards = await client.post(
        "/api/timetable/exceptions",
        headers=headers,
        json={"starts_on": TUESDAY.isoformat(), "ends_on": MONDAY.isoformat(), "kind": "travel"},
    )
    assert backwards.status_code == 422

    unknown_kind = await client.post(
        "/api/timetable/exceptions",
        headers=headers,
        json={"starts_on": MONDAY.isoformat(), "ends_on": MONDAY.isoformat(), "kind": "vacation"},
    )
    assert unknown_kind.status_code == 422

    first = await client.post(
        "/api/timetable/exceptions",
        headers=headers,
        json={"starts_on": MONDAY.isoformat(), "ends_on": WEDNESDAY.isoformat(), "kind": "travel"},
    )
    assert first.status_code == 201
    overlap = await client.post(
        "/api/timetable/exceptions",
        headers=headers,
        json={"starts_on": TUESDAY.isoformat(), "ends_on": TUESDAY.isoformat(), "kind": "sick"},
    )
    assert overlap.status_code == 422
    assert "already covers" in overlap.json()["detail"]


async def test_exceptions_are_user_scoped_over_http(client):
    first, _ = await _auth_headers(client, "exceptions-a@e.com")
    second, _ = await _auth_headers(client, "exceptions-b@e.com")

    created = await client.post(
        "/api/timetable/exceptions",
        headers=first,
        json={"starts_on": MONDAY.isoformat(), "ends_on": MONDAY.isoformat(), "kind": "sick"},
    )
    exception_id = created.json()["id"]

    assert (await client.get("/api/timetable/exceptions", headers=second)).json() == []
    assert (
        await client.get(
            "/api/timetable/exceptions", headers=second, params={"on": MONDAY.isoformat()}
        )
    ).json() == []
    assert (
        await client.patch(
            f"/api/timetable/exceptions/{exception_id}", headers=second, json={"kind": "other"}
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/timetable/exceptions/{exception_id}", headers=second)
    ).status_code == 404


async def test_free_route_reports_the_exception_kind(client, db):
    headers, user_id = await _auth_headers(client, "exceptions-free@e.com")
    await service.add_exception(db, user_id, starts_on=MONDAY, ends_on=MONDAY, kind="holiday")
    await _seed_calendar(db, user_id, [MONDAY])

    response = await client.get(
        "/api/timetable/free", headers=headers, params={"start": MONDAY.isoformat(), "days": 1}
    )

    assert response.status_code == 200, response.text
    assert response.json()["days"][0]["exception"] == "holiday"
