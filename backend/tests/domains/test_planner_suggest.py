"""The deterministic suggested plan for the board→Planner handoff (#4, round 4).

``POST /api/planner/suggest`` is the one non-LLM planning surface: it packs the
board's tasks, in order, into the earliest free future intervals of the user's
day and never writes a slot. The packer tests freeze the Clock seam so "now"
is the round-4 QA clock (08:47 IST), and the route tests pin the response
shape the web planner renders as grey ghost blocks.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.domains.audit.models import AiAuditLog
from app.domains.planner.models import TimeBlock, time_block_tasks
from app.domains.planner.suggest import build_suggested_plan
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")
DAY = date(2026, 10, 23)  # the frozen user-local "today"
FUTURE_DAY = date(2026, 10, 25)
#: 2026-10-23 08:47:42 IST — the round-4 QA handoff clock, so today's first
#: suggested start is 08:50. Future days always start at 09:00.
NOW = datetime(2026, 10, 23, 3, 17, 42, tzinfo=UTC)


class _FrozenDatetime(datetime):
    """A datetime subclass that returns a fixed instant from ``.now(tz)``."""

    _frozen: datetime

    @classmethod
    def now(cls, tz=None):  # type: ignore[override]
        if tz is None:
            return cls._frozen.replace(tzinfo=None)
        return cls._frozen.astimezone(tz)


def _freeze(instant: datetime):
    """Patch ``datetime`` inside ``app.core.time`` so the Clock reads ``instant``."""
    frozen_cls = type("Frozen", (_FrozenDatetime,), {"_frozen": instant})
    return patch("app.core.time.datetime", frozen_cls)


@pytest.fixture
async def user(sample_user, db):
    """The signed-in user, on the demo's IST clock."""
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    return sample_user


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _at(hhmm: str, *, day: date = DAY) -> datetime:
    """The stored (naive-UTC) instant for the user-local wall clock ``hhmm``."""
    return (
        datetime.combine(day, time.fromisoformat(hhmm), tzinfo=IST)
        .astimezone(UTC)
        .replace(tzinfo=None)
    )


async def _task(db, user_id: str, title: str, **fields) -> Task:
    defaults = {"status": "confirmed", "life_area": "work"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _block(
    db,
    user_id: str,
    *,
    starts_at: str,
    ends_at: str | None,
    status: str = "planned",
    block_type: str = "focus",
) -> TimeBlock:
    block = TimeBlock(
        user_id=user_id,
        title="Existing block",
        block_type=block_type,
        life_area="work",
        source="manual",
        starts_at=_at(starts_at),
        ends_at=_at(ends_at) if ends_at is not None else None,
        status=status,
    )
    db.add(block)
    await db.flush()
    return block


def _windows(plan) -> list[tuple[str, str]]:
    return [(block.starts_at, block.ends_at) for block in plan.blocks]


# ---------------------------------------------------------------------------
# The packer
# ---------------------------------------------------------------------------


async def test_packs_tasks_in_the_given_order_from_the_next_five_minute_mark(db, user):
    first = await _task(db, user.id, "Draft the memo")
    second = await _task(db, user.id, "Call the bank", life_area="personal", estimated_minutes=45)
    third = await _task(db, user.id, "Book the flight", estimated_minutes=20)

    with _freeze(NOW):  # 08:47:42 local
        plan = await build_suggested_plan(db, user.id, DAY, [second.id, first.id, third.id])

    assert plan.date == DAY
    assert _windows(plan) == [
        ("08:50", "09:35"),
        ("09:35", "10:05"),
        ("10:05", "10:25"),
    ]
    assert [block.task_ids for block in plan.blocks] == [[second.id], [first.id], [third.id]]
    assert [block.life_area for block in plan.blocks] == ["personal", "work", "work"]
    # Only focus blocks: the packer neither pads with breaks nor invents anything.
    assert {block.block_type for block in plan.blocks} == {"focus"}
    assert plan.skipped_tasks == []


async def test_today_starts_at_the_next_five_minute_mark(db, user):
    task = await _task(db, user.id, "Short one", estimated_minutes=7)

    with _freeze(datetime(2026, 10, 23, 3, 17, 42, tzinfo=UTC)):  # 08:47:42
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "08:57")]


async def test_a_time_already_on_the_mark_keeps_that_mark(db, user):
    task = await _task(db, user.id, "Short one", estimated_minutes=5)

    with _freeze(datetime(2026, 10, 23, 3, 20, 0, tzinfo=UTC)):  # exactly 08:50:00
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "08:55")]


async def test_seconds_past_the_mark_round_up(db, user):
    task = await _task(db, user.id, "Short one", estimated_minutes=5)

    with _freeze(datetime(2026, 10, 23, 3, 20, 30, tzinfo=UTC)):  # 08:50:30
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:55", "09:00")]


async def test_never_starts_before_now_even_with_an_elapsed_block(db, user):
    # QA F-02: the AI plan started at the fixed 08:00 and booked the past. A
    # block that already ended is no obstacle, and the first suggestion is now.
    await _block(db, user.id, starts_at="08:00", ends_at="08:45")
    task = await _task(db, user.id, "Only card", estimated_minutes=45)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "09:35")]


async def test_a_live_block_pushes_the_start_past_its_end(db, user):
    await _block(db, user.id, starts_at="08:30", ends_at="09:30", status="in_progress")
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("09:30", "10:00")]


async def test_planned_and_in_progress_blocks_are_immovable(db, user):
    await _block(db, user.id, starts_at="08:50", ends_at="09:20", status="planned")
    first = await _task(db, user.id, "Planned blocker", estimated_minutes=30)
    second = await _task(db, user.id, "Next", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [first.id, second.id])

    assert _windows(plan) == [("09:20", "09:50"), ("09:50", "10:20")]


@pytest.mark.parametrize("status", ["done", "cancelled"])
async def test_finished_blocks_do_not_block(db, user, status):
    # Only a planned/in_progress block occupies the future; history is history.
    await _block(db, user.id, starts_at="08:50", ends_at="09:20", status=status)
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "09:20")]


async def test_a_block_without_an_end_does_not_block(db, user):
    # A running open-ended focus session has no interval to reserve.
    await _block(db, user.id, starts_at="08:50", ends_at=None, status="in_progress")
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "09:20")]


async def test_timed_gcal_events_are_immovable_and_all_day_ones_are_not(db, user, monkeypatch):
    async def _events(_db, _user_id, _day):
        return [
            {
                "id": "holiday",
                "calendar_id": "cal",
                "summary": "Holiday",
                "start_dt": datetime.combine(DAY, time(0, 0), tzinfo=IST),
                "end_dt": datetime.combine(DAY, time(0, 0), tzinfo=IST).replace(day=DAY.day + 1),
                "all_day": True,
                "status": "confirmed",
            },
            {
                "id": "standup",
                "calendar_id": "cal",
                "summary": "Standup",
                "start_dt": datetime.combine(DAY, time(8, 50), tzinfo=IST),
                "end_dt": datetime.combine(DAY, time(9, 20), tzinfo=IST),
                "all_day": False,
                "status": "confirmed",
            },
        ]

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _events)
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    # The timed event shifts the task; the all-day event must not have skipped it.
    assert _windows(plan) == [("09:20", "09:50")]


async def test_all_day_gcal_events_do_not_block_on_their_own(db, user, monkeypatch):
    async def _events(_db, _user_id, _day):
        return [
            {
                "id": "holiday",
                "calendar_id": "cal",
                "summary": "Holiday",
                "start_dt": datetime.combine(DAY, time(0, 0), tzinfo=IST),
                "end_dt": datetime.combine(DAY, time(0, 0), tzinfo=IST).replace(day=DAY.day + 1),
                "all_day": True,
                "status": "confirmed",
            }
        ]

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _events)
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert _windows(plan) == [("08:50", "09:20")]


async def test_estimated_minutes_are_used_with_default_and_floor(db, user):
    named = await _task(db, user.id, "Named", estimated_minutes=45)
    defaulted = await _task(db, user.id, "Defaulted", estimated_minutes=None)
    tiny = await _task(db, user.id, "Tiny", estimated_minutes=2)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [named.id, defaulted.id, tiny.id])

    assert _windows(plan) == [
        ("08:50", "09:35"),  # estimated_minutes
        ("09:35", "10:05"),  # default 30
        ("10:05", "10:10"),  # floor 5, not the estimated 2
    ]


async def test_tasks_that_cannot_fit_before_ten_pm_are_skipped(db, user):
    huge = await _task(db, user.id, "Impossible", estimated_minutes=900)
    fits = await _task(db, user.id, "Fits", estimated_minutes=5)

    with _freeze(NOW):  # 08:47, so the 900-minute block would end well past 22:00
        plan = await build_suggested_plan(db, user.id, DAY, [huge.id, fits.id])

    # The order is preserved, and a later task still gets the remaining room.
    assert _windows(plan) == [("08:50", "08:55")]
    assert [block.task_ids for block in plan.blocks] == [[fits.id]]
    assert [skipped.task_id for skipped in plan.skipped_tasks] == [huge.id]
    assert plan.skipped_tasks[0].reasoning == "No room left today."


async def test_a_late_clock_skips_everything_with_no_room(db, user):
    task = await _task(db, user.id, "Too late", estimated_minutes=30)

    with _freeze(datetime(2026, 10, 23, 16, 20, 42, tzinfo=UTC)):  # 21:50:42 local
        plan = await build_suggested_plan(db, user.id, DAY, [task.id])

    assert plan.blocks == []
    assert [(item.task_id, item.reasoning) for item in plan.skipped_tasks] == [
        (task.id, "No room left today.")
    ]


async def test_absent_task_ids_use_the_computed_day_rail_in_order(db, user):
    high = await _task(db, user.id, "High priority", priority=1)
    low = await _task(db, user.id, "Low priority", priority=4)

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, None)

    assert [block.task_ids for block in plan.blocks] == [[high.id], [low.id]]


async def test_a_task_already_on_a_planned_block_is_excluded(db, user):
    attached = await _task(db, user.id, "Already placed")
    free = await _task(db, user.id, "Still free")
    block = await _block(db, user.id, starts_at="08:50", ends_at="09:20")
    await db.execute(time_block_tasks.insert().values(time_block_id=block.id, task_id=attached.id))
    await db.flush()

    with _freeze(NOW):
        plan = await build_suggested_plan(db, user.id, DAY, [attached.id, free.id])

    # Excluded from the candidates, not reported as unfittable.
    assert [block.task_ids for block in plan.blocks] == [[free.id]]
    assert plan.skipped_tasks == []


# ---------------------------------------------------------------------------
# The route
# ---------------------------------------------------------------------------


async def _suggest(client, user_id: str, **body):
    with _freeze(NOW):
        return await client.post("/api/planner/suggest", headers=_headers(user_id), json=body)


async def test_suggest_route_returns_the_contract_shape(client, db, user):
    task = await _task(db, user.id, "Draft the memo", estimated_minutes=45)

    response = await _suggest(client, user.id, date=DAY.isoformat(), task_ids=[task.id])

    assert response.status_code == 200, response.text
    assert response.json() == {
        "date": "2026-10-23",
        "blocks": [
            {
                "starts_at": "08:50",
                "ends_at": "09:35",
                "block_type": "focus",
                "life_area": "work",
                "task_ids": [task.id],
            }
        ],
        "skipped_tasks": [],
    }


async def test_suggest_route_never_starts_in_the_past(client, db, user):
    task = await _task(db, user.id, "Only card", estimated_minutes=45)

    response = await _suggest(client, user.id, date=DAY.isoformat(), task_ids=[task.id])

    first = response.json()["blocks"][0]
    assert first["starts_at"] >= "08:47"
    assert first["block_type"] == "focus"


async def test_suggest_route_future_date_starts_at_nine_local(client, db, user):
    task = await _task(db, user.id, "Tomorrow's card", estimated_minutes=30)

    response = await _suggest(client, user.id, date=FUTURE_DAY.isoformat(), task_ids=[task.id])

    assert response.status_code == 200, response.text
    assert [(b["starts_at"], b["ends_at"]) for b in response.json()["blocks"]] == [
        ("09:00", "09:30")
    ]


async def test_suggest_route_date_defaults_to_the_users_today(client, db, user):
    response = await _suggest(client, user.id)

    assert response.status_code == 200, response.text
    assert response.json() == {"date": "2026-10-23", "blocks": [], "skipped_tasks": []}


async def test_empty_board_is_a_quiet_empty_state(client, db, user):
    # QA F-03: an empty TODAY must render the quiet empty state, never an error.
    explicit = await _suggest(client, user.id, task_ids=[])
    implicit = await _suggest(client, user.id)

    assert explicit.status_code == 200, explicit.text
    assert implicit.status_code == 200, implicit.text
    assert explicit.json() == {"date": "2026-10-23", "blocks": [], "skipped_tasks": []}
    assert implicit.json() == {"date": "2026-10-23", "blocks": [], "skipped_tasks": []}


async def test_suggest_route_rejects_an_invalid_date_with_400(client, db, user):
    response = await _suggest(client, user.id, date="24-10-2026")

    assert response.status_code == 400
    assert "YYYY-MM-DD" in response.json()["detail"]


async def test_unknown_or_foreign_task_id_is_422_and_writes_nothing(client, db, user):
    from app.core.models import User

    other = User(email="other-suggest@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await _task(db, other.id, "Not yours")
    mine = await _task(db, user.id, "Mine")

    for task_id in (foreign.id, "does-not-exist"):
        response = await _suggest(
            client, user.id, date=DAY.isoformat(), task_ids=[task_id, mine.id]
        )
        assert response.status_code == 422, (task_id, response.text)
        assert "Task not found" in response.json()["detail"]

    assert (await db.execute(select(TimeBlock))).scalars().all() == []
    assert (await db.execute(select(AiAuditLog))).scalars().all() == []


async def test_duplicate_ids_collapse_and_keep_the_first_position(client, db, user):
    first = await _task(db, user.id, "First", estimated_minutes=30)
    second = await _task(db, user.id, "Second", estimated_minutes=30)

    response = await _suggest(
        client, user.id, date=DAY.isoformat(), task_ids=[second.id, first.id, second.id]
    )

    assert response.status_code == 200, response.text
    assert [block["task_ids"] for block in response.json()["blocks"]] == [
        [second.id],
        [first.id],
    ]


async def test_suggest_is_owner_scoped(client, db, user):
    from app.core.models import User

    other = User(email="other-suggest-2@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    # Another user's live block must not push this user's suggestion.
    await _block(db, other.id, starts_at="08:50", ends_at="09:20", status="in_progress")
    mine = await _task(db, user.id, "Mine", estimated_minutes=30)

    response = await _suggest(client, user.id, date=DAY.isoformat(), task_ids=[mine.id])

    assert response.status_code == 200, response.text
    assert [(b["starts_at"], b["ends_at"]) for b in response.json()["blocks"]] == [
        ("08:50", "09:20")
    ]


async def test_suggest_is_a_read_that_writes_no_slot_or_audit(client, db, user):
    existing = await _block(db, user.id, starts_at="10:00", ends_at="11:00")
    task = await _task(db, user.id, "Only card", estimated_minutes=30)
    before = list((await db.execute(select(TimeBlock))).scalars().all())

    response = await _suggest(client, user.id, date=DAY.isoformat(), task_ids=[task.id])

    assert response.status_code == 200, response.text
    after = list((await db.execute(select(TimeBlock))).scalars().all())
    assert [block.id for block in after] == [block.id for block in before]
    assert [block.id for block in after] == [existing.id]
    assert (await db.execute(select(AiAuditLog))).scalars().all() == []


async def test_suggest_never_reaches_for_an_llm(client, db, user, monkeypatch):
    def _no_llm(*_args, **_kwargs):
        raise AssertionError("the deterministic suggested plan must not call an LLM")

    monkeypatch.setattr("app.ai.llm.get_llm_client", _no_llm)
    task = await _task(db, user.id, "Only card", estimated_minutes=30)

    response = await _suggest(client, user.id, date=DAY.isoformat(), task_ids=[task.id])

    assert response.status_code == 200, response.text
    assert len(response.json()["blocks"]) == 1


async def test_suggest_requires_auth(client, db, user):
    response = await client.post("/api/planner/suggest", json={"date": DAY.isoformat()})

    assert response.status_code in (401, 403)
