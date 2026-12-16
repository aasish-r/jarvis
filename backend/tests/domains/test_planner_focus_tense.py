"""The tense of a focus request picks the one write that serves it (ADR-0065).

Each case replays a production phrase as the arguments its tool should receive
and pins the block that results. The user's zone is Asia/Kolkata (UTC+05:30,
the fixture default); offset-free times are local, as the model sends them.

- Going on now  -> ``start_focus_session``: the one ``in_progress`` block.
- Already over  -> ``log_focus_session``: always ``done``; a length alone ends now.
- Later         -> ``create_slot``: a ``planned`` block (not tested here).
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.time import to_local, user_tz
from app.domains.planner.service import (
    FocusTimeError,
    get_running_focus,
    get_slot,
    log_focus_session,
    start_focus_session,
)
from app.domains.tasks.models import Task

# 2026-12-15 16:43 in Kolkata: "Focused for 30mins on Jarvis privacy" arrived then.
NOW = datetime(2026, 12, 15, 11, 13, tzinfo=UTC)


def _local(hour: int, minute: int) -> datetime:
    """An offset-free local wall-clock time on the evidence day."""
    return datetime(2026, 12, 15, hour, minute)


async def _window(db, user_id, block) -> tuple[str, str]:
    tz = await user_tz(db, user_id)
    return (
        to_local(block.starts_at, tz).strftime("%H:%M"),
        to_local(block.ends_at, tz).strftime("%H:%M"),
    )


# --- Already over: log_focus_session ----------------------------------------


@pytest.mark.parametrize(
    ("phrase", "data", "window"),
    [
        pytest.param(
            "Focused for 30mins on Jarvis privacy",
            {"duration_minutes": 30, "title": "Jarvis privacy"},
            ("16:13", "16:43"),
            id="a-length-alone-ended-now",
        ),
        pytest.param(
            "I focused 1 hour on work. Log it in planner",
            {"duration_minutes": 60, "life_area": "work"},
            ("15:43", "16:43"),
            id="never-ask-when-it-started",
        ),
        pytest.param(
            "Worked on jarvis for 45 mins from 10:15",
            {"duration_minutes": 45, "starts_at": _local(10, 15)},
            ("10:15", "11:00"),
            id="a-start-and-a-length",
        ),
        pytest.param(
            "4:15 to 4:45 is the focus session",
            {"starts_at": _local(16, 10), "ends_at": _local(16, 40)},
            ("16:10", "16:40"),
            id="two-times",
        ),
        pytest.param(
            "Add a 30 min personal focus session ending now",
            {"duration_minutes": 30, "ends_at": _local(16, 43), "life_area": "personal"},
            ("16:13", "16:43"),
            id="an-end-and-a-length",
        ),
        pytest.param(
            "I've been at it since 4pm, just stopped",
            {"starts_at": _local(16, 0)},
            ("16:00", "16:43"),
            id="a-start-alone-ran-until-now",
        ),
    ],
)
async def test_finished_focus_is_recorded_done_with_the_stated_window(
    db, sample_user, phrase, data, window
):
    logged = await log_focus_session(db, sample_user.id, data, now=NOW)
    block = logged.block

    assert block.status == "done", phrase
    assert block.block_type == "focus"
    assert logged.absorbed is None
    assert await _window(db, sample_user.id, block) == window
    assert block.title == data.get("title", "Focus session")
    assert block.life_area == data.get("life_area", "personal")
    assert await get_running_focus(db, sample_user.id) is None


async def test_an_end_the_model_rounds_up_to_the_next_minute_is_now(db, sample_user):
    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "ends_at": _local(16, 44)}, now=NOW
    )
    block = logged.block

    assert block.status == "done"
    assert block.ends_at.replace(tzinfo=UTC) == NOW


@pytest.mark.parametrize(
    ("data", "points_to"),
    [
        pytest.param(
            {"duration_minutes": 30, "starts_at": _local(17, 0)},
            "planner__create_slot",
            id="a-later-window-is-a-plan",
        ),
        pytest.param(
            {"duration_minutes": 30, "starts_at": _local(16, 30)},
            "planner__start_focus",
            id="a-window-still-running-is-a-start",
        ),
    ],
)
async def test_a_window_that_is_not_over_is_refused_with_the_tool_to_use(
    db, sample_user, data, points_to
):
    with pytest.raises(FocusTimeError, match=points_to):
        await log_focus_session(db, sample_user.id, data, now=NOW)

    assert await get_running_focus(db, sample_user.id) is None


async def test_a_log_needs_a_length_or_a_start(db, sample_user):
    with pytest.raises(ValueError, match="how long"):
        await log_focus_session(db, sample_user.id, {}, now=NOW)
    with pytest.raises(ValueError, match="how long"):
        await log_focus_session(db, sample_user.id, {"ends_at": _local(16, 0)}, now=NOW)
    with pytest.raises(ValueError, match="not the 60 minutes"):
        await log_focus_session(
            db,
            sample_user.id,
            {"duration_minutes": 60, "starts_at": _local(16, 0), "ends_at": _local(16, 30)},
            now=NOW,
        )
    with pytest.raises(ValueError, match="1 minute and 24 hours"):
        await log_focus_session(db, sample_user.id, {"duration_minutes": 0}, now=NOW)


# --- A log while a session runs ---------------------------------------------


async def test_a_forgotten_running_session_is_closed_as_the_reported_one(db, sample_user):
    """A timer started before the reported window (and left running) is that
    session: it is closed as the stated window, not left beside the record."""
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=45))

    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "title": "Jarvis privacy"}, now=NOW
    )
    block = logged.block

    assert logged.absorbed == "running"
    assert block.id == running.id
    assert block.status == "done"
    assert block.title == "Jarvis privacy"
    assert await _window(db, sample_user.id, block) == ("16:13", "16:43")
    assert await get_running_focus(db, sample_user.id) is None


async def test_a_session_started_late_but_covering_most_of_the_window_is_the_one(db, sample_user):
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=20))

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed == "running"
    assert logged.block.id == running.id


async def test_a_session_just_started_keeps_running_beside_the_reported_one(db, sample_user):
    """Started at 16:41, then at 16:43 "I just finished a 30 min focus session":
    the new session is the next focus, not the finished one. It keeps running,
    and the record ends where it began so the two never overlap."""
    running, _ = await start_focus_session(
        db, sample_user.id, title="Next thing", now=NOW - timedelta(minutes=2)
    )

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed is None
    assert logged.still_running is not None and logged.still_running.id == running.id
    assert logged.block.id != running.id
    assert await _window(db, sample_user.id, logged.block) == ("16:13", "16:41")
    still = await get_running_focus(db, sample_user.id)
    assert still.id == running.id
    assert (still.status, still.title, still.ends_at) == ("in_progress", "Next thing", None)


async def test_closing_the_running_session_keeps_its_area_and_adds_the_tasks(db, sample_user):
    work = Task(user_id=sample_user.id, title="Review", status="confirmed", life_area="work")
    home = Task(user_id=sample_user.id, title="Trip", status="confirmed", life_area="personal")
    db.add_all([work, home])
    await db.flush()
    running, _ = await start_focus_session(
        db, sample_user.id, task_ids=[home.id], life_area="work", now=NOW - timedelta(minutes=40)
    )

    # Mixed work/personal links never fail on a derived area: the session's own holds.
    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 40, "task_ids": [work.id]}, now=NOW
    )
    block = logged.block

    assert logged.absorbed == "running"
    refreshed = await get_slot(db, sample_user.id, block.id)
    assert refreshed.life_area == "work"
    assert {task.id for task in refreshed.tasks} == {work.id, home.id}


async def test_focus_logged_from_earlier_in_the_day_leaves_the_running_session_alone(
    db, sample_user
):
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=10))

    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 45, "starts_at": _local(10, 15)}, now=NOW
    )
    block = logged.block

    assert logged.absorbed is None
    assert block.id != running.id
    assert block.status == "done"
    assert (await get_running_focus(db, sample_user.id)).id == running.id


# --- Going on now: start_focus_session --------------------------------------


async def test_start_a_work_focus_session_on_a_named_subject(db, sample_user):
    """ "Start a work focus session" was answered "I can't tag focus sessions as
    work" (2026-12-15); "Start a jarvis focus session" kept the title "Focus session"."""
    block, created = await start_focus_session(
        db, sample_user.id, title="Jarvis", life_area="work", now=NOW
    )

    assert created
    assert block.status == "in_progress"
    assert (block.title, block.life_area) == ("Jarvis", "work")
    assert block.ends_at is None


async def test_a_session_started_earlier_runs_from_its_real_start(db, sample_user):
    """ "Start a focus session from 11:45 AM" was started at 12:32 (2026-10-27)."""
    block, created = await start_focus_session(
        db, sample_user.id, started_at=_local(16, 0), duration_minutes=60, now=NOW
    )

    assert created
    assert block.status == "in_progress"
    assert await _window(db, sample_user.id, block) == ("16:00", "17:00")


async def test_a_start_a_minute_ahead_is_now(db, sample_user):
    block, _ = await start_focus_session(db, sample_user.id, started_at=_local(16, 44), now=NOW)

    assert block.starts_at.replace(tzinfo=UTC) == NOW


@pytest.mark.parametrize(
    ("kwargs", "points_to"),
    [
        pytest.param(
            {"started_at": _local(15, 0), "duration_minutes": 30},
            "planner__finish_focus",
            id="a-start-whose-length-has-run-out-is-finished-focus",
        ),
        pytest.param(
            {"started_at": _local(18, 0)},
            "planner__create_slot",
            id="a-later-start-is-a-plan",
        ),
    ],
)
async def test_a_start_that_is_not_now_is_refused_with_the_tool_to_use(
    db, sample_user, kwargs, points_to
):
    with pytest.raises(FocusTimeError, match=points_to):
        await start_focus_session(db, sample_user.id, now=NOW, **kwargs)

    assert await get_running_focus(db, sample_user.id) is None


async def test_a_running_session_keeps_its_identity_when_start_is_asked_again(db, sample_user):
    running, _ = await start_focus_session(db, sample_user.id, title="Jarvis", now=NOW)

    again, created = await start_focus_session(
        db, sample_user.id, title="Other", life_area="work", started_at=_local(15, 0), now=NOW
    )

    assert created is False
    assert again.id == running.id
    assert (again.title, again.life_area) == ("Jarvis", "personal")


# --- A log over a planned focus slot -----------------------------------------


async def _plan(db, user_id, start, end, *, block_type="focus", title="Deep work", task_ids=()):
    from app.domains.planner.service import create_slot

    return await create_slot(
        db,
        user_id,
        {
            "block_type": block_type,
            "source": "manual",
            "title": title,
            "starts_at": start,
            "ends_at": end,
            "task_ids": list(task_ids),
        },
    )


async def test_a_log_matching_a_planned_focus_slot_completes_that_slot(db, sample_user):
    """The planned slot was the session: it is ticked, not duplicated."""
    slot = await _plan(db, sample_user.id, _local(16, 13), _local(16, 43))

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed == "planned"
    assert logged.block.id == slot.id
    assert logged.block.status == "done"
    assert logged.block.title == "Deep work"  # its own title, none was given
    assert logged.completion is not None and logged.completion.summary
    assert logged.prior["status"] == "planned"


async def test_completing_a_planned_slot_from_a_log_cancels_its_pending_check_in(db, sample_user):
    """The tick path runs: a check-in still pending for the slot is cancelled."""
    from sqlalchemy import select

    from app.domains.notifications.models import Notification

    now = datetime.now(UTC)
    slot = await _plan(db, sample_user.id, now - timedelta(minutes=35), now - timedelta(minutes=5))

    def checkin_statuses():
        return select(Notification.status).where(
            Notification.ref_id == slot.id, Notification.kind == "focus_checkin"
        )

    assert list((await db.execute(checkin_statuses())).scalars()) == ["pending"]

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30})

    assert logged.block.id == slot.id
    assert list((await db.execute(checkin_statuses())).scalars()) == ["cancelled"]


async def test_a_partly_overlapping_planned_slot_is_retimed_to_the_stated_window(db, sample_user):
    work = Task(user_id=sample_user.id, title="Review", status="confirmed", life_area="work")
    db.add(work)
    await db.flush()
    slot = await _plan(db, sample_user.id, _local(16, 0), _local(17, 0))

    logged = await log_focus_session(
        db,
        sample_user.id,
        {"duration_minutes": 30, "title": "Privacy review", "task_ids": [work.id]},
        now=NOW,
    )

    assert logged.block.id == slot.id
    assert await _window(db, sample_user.id, logged.block) == ("16:13", "16:43")
    refreshed = await get_slot(db, sample_user.id, slot.id)
    assert refreshed.title == "Privacy review"
    assert {task.id for task in refreshed.tasks} == {work.id}


async def test_of_two_overlapping_planned_slots_the_largest_overlap_wins(db, sample_user):
    small = await _plan(db, sample_user.id, _local(16, 0), _local(16, 20), title="Small")
    large = await _plan(db, sample_user.id, _local(16, 20), _local(17, 0), title="Large")

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.block.id == large.id
    assert (await get_slot(db, sample_user.id, small.id)).status == "planned"
    small_window = await _window(db, sample_user.id, await get_slot(db, sample_user.id, small.id))
    assert small_window == ("16:00", "16:20")


async def test_a_meeting_is_never_the_logged_session(db, sample_user):
    meeting = await _plan(
        db, sample_user.id, _local(16, 13), _local(16, 43), block_type="meeting", title="Sync"
    )

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed is None
    assert logged.block.id != meeting.id
    assert (await get_slot(db, sample_user.id, meeting.id)).status == "planned"


async def test_a_planned_slot_that_does_not_overlap_is_left_alone(db, sample_user):
    slot = await _plan(db, sample_user.id, _local(17, 0), _local(18, 0))

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed is None
    assert (await get_slot(db, sample_user.id, slot.id)).status == "planned"


async def test_the_running_session_wins_over_a_planned_slot(db, sample_user):
    slot = await _plan(db, sample_user.id, _local(16, 13), _local(16, 43))
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=20))

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed == "running"
    assert logged.block.id == running.id
    assert (await get_slot(db, sample_user.id, slot.id)).status == "planned"


async def test_a_log_that_only_touches_a_plan_leaves_the_plan_alone(db, sample_user):
    """'Deep work' planned 09:25–11:00; "worked 30 mins from 9:00" shares 5
    minutes with it. It is not that plan: a separate record, the plan intact."""
    plan = await _plan(db, sample_user.id, _local(9, 25), _local(11, 0))

    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "starts_at": _local(9, 0)}, now=NOW
    )

    assert logged.absorbed is None
    assert logged.block.id != plan.id
    assert await _window(db, sample_user.id, logged.block) == ("09:00", "09:30")
    kept = await get_slot(db, sample_user.id, plan.id)
    assert kept.status == "planned"
    assert await _window(db, sample_user.id, kept) == ("09:25", "11:00")


async def test_a_short_log_inside_a_long_plan_is_not_the_plan(db, sample_user):
    """30 minutes inside a 3-hour plan is all of the log but a sixth of the plan."""
    plan = await _plan(db, sample_user.id, _local(14, 0), _local(17, 0))

    logged = await log_focus_session(db, sample_user.id, {"duration_minutes": 30}, now=NOW)

    assert logged.absorbed is None
    assert (await get_slot(db, sample_user.id, plan.id)).status == "planned"


# --- A log that names its block -----------------------------------------------


async def test_a_named_running_session_is_closed_as_the_window_without_matching(db, sample_user):
    """Started two minutes ago, yet named by id: the caller said it is that one."""
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=2))

    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30}, block_id=running.id, now=NOW
    )

    assert logged.absorbed == "running"
    assert logged.block.id == running.id
    assert await _window(db, sample_user.id, logged.block) == ("16:13", "16:43")


async def test_a_named_planned_slot_is_completed_as_the_window_without_matching(db, sample_user):
    plan = await _plan(db, sample_user.id, _local(9, 25), _local(11, 0))
    other = await _plan(db, sample_user.id, _local(16, 13), _local(16, 43), title="Other")

    logged = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30}, block_id=plan.id, now=NOW
    )

    assert (logged.absorbed, logged.block.id) == ("planned", plan.id)
    assert logged.block.status == "done"
    assert await _window(db, sample_user.id, logged.block) == ("16:13", "16:43")
    assert (await get_slot(db, sample_user.id, other.id)).status == "planned"


@pytest.mark.parametrize("kind", ["meeting", "done-focus", "missing"])
async def test_a_named_block_that_cannot_be_the_session_is_refused_without_a_write(
    db, sample_user, kind
):
    if kind == "missing":
        block_id = "no-such-slot"
        target = None
    else:
        target = await _plan(
            db,
            sample_user.id,
            _local(16, 13),
            _local(16, 43),
            block_type="meeting" if kind == "meeting" else "focus",
            title="Original",
        )
        if kind == "done-focus":
            target.status = "done"
            await db.flush()
        block_id = target.id

    with pytest.raises(ValueError, match="not found|only a running or planned focus"):
        await log_focus_session(
            db,
            sample_user.id,
            {"duration_minutes": 30, "title": "Renamed"},
            block_id=block_id,
            now=NOW,
        )

    if target is not None:
        again = await get_slot(db, sample_user.id, target.id)
        assert again.title == "Original"
        assert await _window(db, sample_user.id, again) == ("16:13", "16:43")


async def test_a_refused_window_changes_nothing_on_the_running_session(db, sample_user):
    running, _ = await start_focus_session(
        db, sample_user.id, title="Original", now=NOW - timedelta(minutes=45)
    )

    with pytest.raises(FocusTimeError):
        await log_focus_session(
            db,
            sample_user.id,
            {"duration_minutes": 30, "starts_at": _local(17, 0), "title": "Renamed"},
            block_id=running.id,
            now=NOW,
        )

    still = await get_running_focus(db, sample_user.id)
    assert (still.id, still.title, still.status) == (running.id, "Original", "in_progress")
