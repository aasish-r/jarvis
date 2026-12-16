"""The tense of a focus request picks the one write that serves it (ADR-0064).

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
    block, closed_running = await log_focus_session(db, sample_user.id, data, now=NOW)

    assert block.status == "done", phrase
    assert block.block_type == "focus"
    assert closed_running is False
    assert await _window(db, sample_user.id, block) == window
    assert block.title == data.get("title", "Focus session")
    assert block.life_area == data.get("life_area", "personal")
    assert await get_running_focus(db, sample_user.id) is None


async def test_an_end_the_model_rounds_up_to_the_next_minute_is_now(db, sample_user):
    block, _ = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "ends_at": _local(16, 44)}, now=NOW
    )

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


async def test_reporting_the_running_session_as_finished_closes_it_as_reported(db, sample_user):
    """The 2026-12-15 incident, replayed with the right tools: a session was
    (wrongly) running from 16:43; "Started 30mins back" logs 30 minutes ending
    now. Focus never overlaps itself, so the running block becomes the record
    16:13–16:43 — not a second block beside a session still running."""
    running, _ = await start_focus_session(
        db, sample_user.id, duration_minutes=30, now=NOW - timedelta(seconds=20)
    )

    block, closed_running = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 30, "title": "Jarvis privacy"}, now=NOW
    )

    assert closed_running is True
    assert block.id == running.id
    assert block.status == "done"
    assert block.title == "Jarvis privacy"
    assert await _window(db, sample_user.id, block) == ("16:13", "16:43")
    assert await get_running_focus(db, sample_user.id) is None


async def test_closing_the_running_session_keeps_its_area_and_adds_the_tasks(db, sample_user):
    work = Task(user_id=sample_user.id, title="Review", status="confirmed", life_area="work")
    home = Task(user_id=sample_user.id, title="Trip", status="confirmed", life_area="personal")
    db.add_all([work, home])
    await db.flush()
    running, _ = await start_focus_session(
        db, sample_user.id, task_ids=[home.id], life_area="work", now=NOW - timedelta(minutes=40)
    )

    # Mixed work/personal links never fail on a derived area: the session's own holds.
    block, closed_running = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 40, "task_ids": [work.id]}, now=NOW
    )

    assert closed_running is True
    refreshed = await get_slot(db, sample_user.id, block.id)
    assert refreshed.life_area == "work"
    assert {task.id for task in refreshed.tasks} == {work.id, home.id}


async def test_focus_logged_from_earlier_in_the_day_leaves_the_running_session_alone(
    db, sample_user
):
    running, _ = await start_focus_session(db, sample_user.id, now=NOW - timedelta(minutes=10))

    block, closed_running = await log_focus_session(
        db, sample_user.id, {"duration_minutes": 45, "starts_at": _local(10, 15)}, now=NOW
    )

    assert closed_running is False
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
