"""Timetable model, seed, correction pass and HTTP surface (#195)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.core.effects import current_effects, drain_effects
from app.domains.sleep.models import SleepLog
from app.domains.timetable import schedule, service
from app.domains.timetable.models import RoutineWindow
from app.domains.timetable.schemas import RoutineWindowIn

IST = ZoneInfo("Asia/Kolkata")

# A fixed Monday (only weekday cycles matter for the timetable arithmetic).
MONDAY = date(2026, 11, 9)


# --- helpers -----------------------------------------------------------------


def _local_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _night(offset: int = 2) -> date:
    return _local_today() - timedelta(days=offset)


async def _auth_headers(client, email: str = "timetable@e.com") -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": "p", "name": "T"}
    )
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def _seed_manual_sleep(
    db,
    user_id: str,
    *,
    bed: time = time(22, 30),
    wake: time = time(6, 45),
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


def _window(
    kind: str = "sleep",
    weekdays: list[int] | None = None,
    start_time: time = time(22, 30),
    duration_minutes: int = 495,
) -> RoutineWindowIn:
    return RoutineWindowIn(
        kind=kind,
        weekdays=weekdays if weekdays is not None else list(range(7)),
        start_time=start_time,
        duration_minutes=duration_minutes,
    )


def _payload(
    kind: str = "sleep",
    weekdays: list[int] | None = None,
    start_time: str = "22:30",
    duration_minutes: int = 495,
) -> dict:
    return {
        "kind": kind,
        "weekdays": weekdays if weekdays is not None else list(range(7)),
        "start_time": start_time,
        "duration_minutes": duration_minutes,
    }


async def _count(db) -> int:
    return (await db.execute(select(func.count()).select_from(RoutineWindow))).scalar_one()


# --- seed --------------------------------------------------------------------


async def test_seed_creates_a_sleep_draft_from_inference(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    drain_effects()

    result = await service.seed_timetable(db, sample_user.id)

    assert result.seeded is True
    assert result.reason == "seeded"
    assert result.timetable.status == "draft_from_inference"
    windows = result.timetable.windows
    assert len(windows) == 1
    window = windows[0]
    assert (window.kind, window.source) == ("sleep", "inferred")
    assert window.start_time == time(22, 30)
    assert window.duration_minutes == 495
    assert schedule.weekdays_from_mask(window.weekdays) == tuple(range(7))
    assert "timetable" in current_effects()


async def test_seed_is_idempotent(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    first = await service.seed_timetable(db, sample_user.id)
    second = await service.seed_timetable(db, sample_user.id)

    assert first.seeded is True
    assert second.seeded is False
    assert second.reason == "already_configured"
    assert await _count(db) == 1


async def test_seed_without_inference_fabricates_nothing(db, sample_user):
    result = await service.seed_timetable(db, sample_user.id)

    assert result.seeded is False
    assert result.reason == "no_inference"
    assert result.timetable.status == "not_configured"
    assert await _count(db) == 0


async def test_seed_does_not_override_a_corrected_timetable(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    await service.replace_timetable(
        db, sample_user.id, [_window(kind="work", start_time=time(9), duration_minutes=480)]
    )

    result = await service.seed_timetable(db, sample_user.id)

    assert result.seeded is False
    assert result.reason == "already_configured"
    assert result.timetable.status == "declared"
    view = await service.get_timetable(db, sample_user.id)
    assert [(row.kind, row.source) for row in view.windows] == [("work", "declared")]


# --- correction pass ---------------------------------------------------------


async def test_correction_replaces_the_draft_with_the_declared_set(db, sample_user):
    await _seed_manual_sleep(db, sample_user.id)
    await service.seed_timetable(db, sample_user.id)
    drain_effects()

    view = await service.replace_timetable(
        db,
        sample_user.id,
        [
            _window("sleep", list(range(7)), time(22, 30), 495),
            _window("work", [0, 1, 2, 3, 4], time(9), 480),
            _window("focus", [0, 1, 2, 3, 4], time(10), 120),
        ],
    )

    assert view.status == "declared"
    assert len(view.windows) == 3
    assert {row.kind for row in view.windows} == {"sleep", "work", "focus"}
    assert all(row.source == "declared" for row in view.windows)
    # The inferred draft row is gone, not duplicated.
    assert await _count(db) == 3
    assert "timetable" in current_effects()


async def test_correction_keeps_per_weekday_masks(db, sample_user):
    view = await service.replace_timetable(
        db,
        sample_user.id,
        [_window("focus", [0, 1, 2, 3, 4], time(10), 60)],
    )

    window = view.windows[0]
    assert schedule.weekdays_from_mask(window.weekdays) == (0, 1, 2, 3, 4)
    assert window.weekdays == "MTWTF--"


async def test_correction_rejects_an_empty_set(db, sample_user):
    with pytest.raises(ValueError, match="at least one window"):
        await service.replace_timetable(db, sample_user.id, [])


async def test_correction_allows_cross_kind_structure_layers(db, sample_user):
    """Focus inside work is the intended shape; only same-kind overlaps are errors."""
    view = await service.replace_timetable(
        db,
        sample_user.id,
        [
            _window("work", [0], time(9), 480),
            _window("focus", [0], time(10), 120),
        ],
    )

    assert view.status == "declared"
    assert len(view.windows) == 2


async def test_correction_rejects_same_kind_overlaps(db, sample_user):
    with pytest.raises(ValueError, match="two sleep windows overlap"):
        await service.replace_timetable(
            db,
            sample_user.id,
            [
                _window("sleep", [0], time(22), 480),
                _window("sleep", [0], time(23), 60),
            ],
        )


async def test_correction_rejects_cross_midnight_same_kind_spill_overlap(db, sample_user):
    # Monday 22:00 + 10h claims Tuesday 00:00–08:00; a Tuesday sleep window at
    # 07:00 overlaps it, and both are sleep.
    with pytest.raises(ValueError, match="two sleep windows overlap"):
        await service.replace_timetable(
            db,
            sample_user.id,
            [
                _window("sleep", [0], time(22), 600),
                _window("sleep", [1], time(7), 120),
            ],
        )


async def test_correction_validation_leaves_the_previous_set_untouched(db, sample_user):
    await service.replace_timetable(db, sample_user.id, [_window("sleep", [0], time(22), 480)])

    with pytest.raises(ValueError, match="two focus windows overlap"):
        await service.replace_timetable(
            db,
            sample_user.id,
            [
                _window("focus", [0], time(10), 120),
                _window("focus", [0], time(11), 60),
            ],
        )

    view = await service.get_timetable(db, sample_user.id)
    assert len(view.windows) == 1
    assert view.windows[0].kind == "sleep"


async def test_windows_are_user_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other-timetable@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()

    await service.replace_timetable(db, sample_user.id, [_window("sleep", [0], time(22), 480)])
    other_view = await service.get_timetable(db, other.id)

    assert other_view.status == "not_configured"
    assert await _count(db) == 1


# --- HTTP surface ------------------------------------------------------------


async def test_timetable_routes_require_auth(client):
    response = await client.get("/api/timetable")
    assert response.status_code == 401


async def test_timetable_route_flow(client, db):
    headers, user_id = await _auth_headers(client)

    empty = await client.get("/api/timetable", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == {"status": "not_configured", "windows": []}

    await _seed_manual_sleep(db, user_id)
    seeded = await client.post("/api/timetable/seed", headers=headers)
    assert seeded.status_code == 200
    body = seeded.json()
    assert body["seeded"] is True
    assert body["timetable"]["status"] == "draft_from_inference"
    assert body["timetable"]["windows"][0]["source"] == "inferred"

    again = await client.post("/api/timetable/seed", headers=headers)
    assert again.json()["seeded"] is False

    replaced = await client.put(
        "/api/timetable",
        headers=headers,
        json={
            "windows": [
                _payload("sleep", list(range(7)), "22:30", 495),
                _payload("work", [0, 1, 2, 3, 4], "09:00", 480),
            ]
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["status"] == "declared"
    assert len(replaced.json()["windows"]) == 2
    assert "timetable" in replaced.headers.get("x-data-effects", "").split(",")


async def test_timetable_route_rejects_invalid_correction_without_writing(client, db):
    headers, _ = await _auth_headers(client, "timetable-422@e.com")
    created = await client.put(
        "/api/timetable",
        headers=headers,
        json={"windows": [_payload("sleep", [0], "22:00", 480)]},
    )
    assert created.status_code == 200, created.text

    cases = [
        {"windows": []},
        {"windows": [_payload("nap", [0], "10:00", 60)]},
        {"windows": [_payload("focus", [], "10:00", 60)]},
        {"windows": [_payload("focus", [7], "10:00", 60)]},
        {"windows": [_payload("focus", [0], "10:00", 0)]},
        {"windows": [_payload("focus", [0], "10:00", 1441)]},
        {
            "windows": [
                _payload("sleep", [0], "22:00", 480),
                _payload("sleep", [0], "23:00", 60),
            ]
        },
        {
            "windows": [
                _payload("sleep", [0], "22:00", 600),
                _payload("sleep", [1], "07:00", 120),
            ]
        },
    ]
    for case in cases:
        response = await client.put("/api/timetable", headers=headers, json=case)
        assert response.status_code == 422, (case, response.text)

    # The accepted structure survived every rejected pass.
    current = await client.get("/api/timetable", headers=headers)
    assert len(current.json()["windows"]) == 1
    assert current.json()["status"] == "declared"


async def test_weekday_mask_matches_the_planner_convention():
    """The timetable re-implements the planner's MTWTFSS mask; keep them equal."""
    from app.domains.planner.recurrence import mask_from_weekdays as planner_mask

    for weekdays in ([], [0], [0, 1, 2, 3, 4], [5, 6], list(range(7))):
        assert schedule.mask_from_weekdays(weekdays) == planner_mask(weekdays)
