"""Planner capabilities for recurrence, completion, focus, and the day pane."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.planner import (
    CompleteSlotInput,
    CreateSlotInput,
    FinishFocusInput,
    ShowDayInput,
    StartFocusInput,
    UncompleteSlotInput,
    UpdateSlotInput,
)
from app.ai.capabilities.views import get_view_component_spec
from app.domains.planner.schemas import RecurrenceInput
from app.domains.planner.service import get_slot


def _registry():
    return build_default_registry()


def _context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id, today=date.today())


async def _run(db, sample_user, name: str, params):
    capability = _registry().get(name)
    return await capability.run(_context(db, sample_user), params)


def test_new_planner_capabilities_are_registered():
    registry = _registry()
    for name in (
        "planner.show_day",
        "planner.complete_slot",
        "planner.uncomplete_slot",
        "planner.start_focus",
        "planner.finish_focus",
        "planner.undo_focus_start",
    ):
        assert registry.get(name) is not None, name

    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "planner__undo_focus_start" not in tool_names
    assert "planner__start_focus" in tool_names
    # Finished focus is recorded through planner.finish_focus (ADR-0065).
    assert "planner__create_focus_session" not in tool_names


def test_day_calendar_view_component_actions():
    spec = get_view_component_spec("planner.dayCalendar")
    assert spec is not None
    assert spec.title == "Your day"
    assert spec.form == "pane"
    assert spec.actions["complete"].capability == "planner.complete_slot"
    assert spec.actions["uncomplete"].capability == "planner.uncomplete_slot"
    assert spec.actions["update_slot"].capability == "planner.update_slot"
    assert spec.actions["delete_slot"].capability == "planner.delete_slot"
    assert spec.actions["create_slot"].capability == "planner.create_slot"


async def test_finish_focus_with_a_length_records_a_session_that_ended_now(db, sample_user):
    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(duration_minutes=60, title="Writing", life_area="work"),
    )

    assert (result.output["title"], result.output["life_area"]) == ("Writing", "work")
    assert result.output["elapsed_minutes"] == 60
    assert result.output["summary"].startswith("Logged 60 min of focus")
    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.ends_at - block.starts_at == timedelta(minutes=60)
    assert abs(block.ends_at.replace(tzinfo=UTC) - datetime.now(UTC)) < timedelta(minutes=1)
    assert block.status == "done"
    assert result.views[0].component_id == "planner.sessionResolution"
    assert result.undo.capability == "planner.delete_slot"
    assert result.undo.params == {"block_id": result.output["block_id"]}


async def test_finish_focus_with_a_length_refuses_a_window_that_ends_later(db, sample_user):
    from app.domains.planner.service import FocusTimeError

    with pytest.raises(FocusTimeError, match="planner__create_slot"):
        await _run(
            db,
            sample_user,
            "planner.finish_focus",
            FinishFocusInput(duration_minutes=45, starts_at=datetime.now(UTC) + timedelta(hours=2)),
        )


async def test_a_recorded_focus_session_undo_takes_the_record_back(db, sample_user):
    result = await _run(
        db, sample_user, "planner.finish_focus", FinishFocusInput(duration_minutes=60)
    )
    undo = _registry().get(result.undo.capability)

    await undo.run(_context(db, sample_user), undo.input_schema.model_validate(result.undo.params))

    # Undoing a mislogged session removes it; it must not linger as a drop the
    # coach would count as a miss (ADR-0064).
    assert await get_slot(db, sample_user.id, result.output["block_id"]) is None


async def test_a_reported_length_over_the_running_session_closes_it_and_undo_resumes_it(
    db, sample_user
):
    # Started 25 minutes ago: it covers most of the 30 reported minutes.
    started = await _run(
        db,
        sample_user,
        "planner.start_focus",
        StartFocusInput(duration_minutes=30, started_at=datetime.now(UTC) - timedelta(minutes=25)),
    )
    block_id = started.output["block_id"]
    before = await get_slot(db, sample_user.id, block_id)
    started_at, planned_end = before.starts_at, before.ends_at

    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(duration_minutes=30, title="Privacy review"),
    )

    assert result.output["block_id"] == block_id
    assert (await get_slot(db, sample_user.id, block_id)).status == "done"
    assert "closed the session that was running" in result.output["summary"]
    assert result.undo.capability == "planner.restore_slot"

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )
    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "in_progress"
    assert (restored.starts_at, restored.ends_at) == (started_at, planned_end)
    assert restored.title == "Focus session"


async def test_finish_focus_with_a_length_derives_the_end_from_a_past_start(db, sample_user):
    starts_at = datetime.now(UTC) - timedelta(hours=2)

    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(duration_minutes=90, starts_at=starts_at),
    )

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.status == "done"
    assert block.ends_at - block.starts_at == timedelta(minutes=90)


async def test_a_reported_length_over_a_planned_slot_completes_it_and_undo_restores_it(
    db, sample_user
):
    from app.domains.tasks.models import Task

    planned_task = Task(user_id=sample_user.id, title="Draft", status="confirmed")
    added_task = Task(user_id=sample_user.id, title="Edit", status="confirmed")
    db.add_all([planned_task, added_task])
    await db.flush()
    now = datetime.now(UTC).replace(microsecond=0)
    slot = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            title="Deep work",
            starts_at=now - timedelta(minutes=40),
            ends_at=now - timedelta(minutes=5),
            task_ids=[planned_task.id],
        ),
    )
    slot_id = slot.output["block_id"]
    before = await get_slot(db, sample_user.id, slot_id)
    planned_window = (before.starts_at, before.ends_at)

    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(duration_minutes=30, task_ids=[added_task.id]),
    )

    assert result.output["block_id"] == slot_id
    assert "completed your planned slot 'Deep work'" in result.output["summary"]
    done = await get_slot(db, sample_user.id, slot_id)
    assert done.status == "done"
    assert done.ends_at - done.starts_at == timedelta(minutes=30)
    assert {task.id for task in done.tasks} == {planned_task.id, added_task.id}

    restore = _registry().get(result.undo.capability)
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )
    restored = await get_slot(db, sample_user.id, slot_id)
    assert restored.status == "planned"
    assert (restored.starts_at, restored.ends_at) == planned_window
    assert {task.id for task in restored.tasks} == {planned_task.id}
    assert restored.title == "Deep work"


async def test_finishing_the_running_session_can_name_what_it_was_on(db, sample_user):
    """ "I'm done, it was the report": no times ends the running one now, named."""
    started = await _run(db, sample_user, "planner.start_focus", StartFocusInput())

    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(title="Report", life_area="work"),
    )

    assert result.output["block_id"] == started.output["block_id"]
    assert result.output["summary"].startswith("Focus ended")
    block = await get_slot(db, sample_user.id, started.output["block_id"])
    assert (block.status, block.title, block.life_area) == ("done", "Report", "work")

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )
    restored = await get_slot(db, sample_user.id, block.id)
    assert (restored.status, restored.title, restored.ends_at) == (
        "in_progress",
        "Focus session",
        None,
    )


async def test_finishing_a_block_that_is_not_running_writes_nothing(db, sample_user):
    """A refused finish must not leave its rename behind (errors do not roll back)."""
    now = datetime.now(UTC)
    slot = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            title="Original",
            starts_at=now + timedelta(hours=1),
            ends_at=now + timedelta(hours=2),
        ),
    )

    with pytest.raises(ValueError, match="not a running focus session"):
        await _run(
            db,
            sample_user,
            "planner.finish_focus",
            FinishFocusInput(block_id=slot.output["block_id"], title="Renamed", life_area="work"),
        )

    block = await get_slot(db, sample_user.id, slot.output["block_id"])
    assert (block.title, block.status) == ("Original", "planned")


async def test_a_length_with_a_block_id_acts_on_that_block_only(db, sample_user):
    now = datetime.now(UTC)
    named = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            title="Named",
            starts_at=now - timedelta(hours=5),
            ends_at=now - timedelta(hours=4),
        ),
    )
    overlapping = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            title="Overlapping",
            starts_at=now - timedelta(minutes=30),
            ends_at=now,
        ),
    )

    result = await _run(
        db,
        sample_user,
        "planner.finish_focus",
        FinishFocusInput(block_id=named.output["block_id"], duration_minutes=30),
    )

    assert result.output["block_id"] == named.output["block_id"]
    assert (await get_slot(db, sample_user.id, named.output["block_id"])).status == "done"
    untouched = await get_slot(db, sample_user.id, overlapping.output["block_id"])
    assert untouched.status == "planned"


async def test_finish_with_nothing_running_points_at_recording_a_length(db, sample_user):
    with pytest.raises(ValueError, match="duration_minutes"):
        await _run(db, sample_user, "planner.finish_focus", FinishFocusInput())


async def test_start_focus_takes_a_title_and_life_area(db, sample_user):
    result = await _run(
        db,
        sample_user,
        "planner.start_focus",
        StartFocusInput(title="Jarvis", life_area="work"),
    )

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert (block.status, block.title, block.life_area) == ("in_progress", "Jarvis", "work")


async def test_show_day_renders_the_day_calendar(db, sample_user):
    result = await _run(db, sample_user, "planner.show_day", ShowDayInput(date="2026-09-16"))

    assert result.output["date"] == "2026-09-16"
    assert len(result.views) == 1
    assert result.views[0].component_id == "planner.dayCalendar"
    assert result.views[0].params == {"date": "2026-09-16"}


async def test_show_day_lists_the_days_slots_with_ids(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="meeting",
            starts_at=datetime(2026, 9, 16, 9, 0),
            ends_at=datetime(2026, 9, 16, 9, 15),
            title="Standup",
        ),
    )

    result = await _run(db, sample_user, "planner.show_day", ShowDayInput(date="2026-09-16"))

    slots = result.output["slots"]
    assert [slot["block_id"] for slot in slots] == [created.output["block_id"]]
    assert slots[0]["title"] == "Standup"
    assert slots[0]["status"] == "planned"
    assert slots[0]["starts_at"] == "2026-09-16T09:00"


async def test_show_day_rejects_a_bad_date(db, sample_user):
    with pytest.raises(ValueError, match="Invalid date"):
        await _run(db, sample_user, "planner.show_day", ShowDayInput(date="not-a-date"))


async def test_create_slot_capability_with_recurrence_renders_the_day(db, sample_user):
    result = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Morning writing",
            recurrence=RecurrenceInput(freq="weekly", weekdays=[0, 1, 2, 3, 4]),
        ),
    )

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.series_id is not None
    assert [view.component_id for view in result.views] == ["planner.dayCalendar"]
    assert result.views[0].params["date"] == "2026-09-14"


async def test_update_slot_capability_with_scope_renders_the_day(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Morning writing",
            recurrence=RecurrenceInput(freq="weekly", weekdays=[0, 1, 2, 3, 4]),
        ),
    )
    result = await _run(
        db,
        sample_user,
        "planner.update_slot",
        UpdateSlotInput(block_id=created.output["block_id"], title="Deep work", scope="all"),
    )

    assert result.output["title"] == "Deep work"
    assert result.views[0].component_id == "planner.dayCalendar"


async def test_complete_slot_capability_returns_completion_and_undo(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Writing",
        ),
    )
    block_id = created.output["block_id"]

    result = await _run(
        db, sample_user, "planner.complete_slot", CompleteSlotInput(block_id=block_id)
    )

    assert result.output["slot"]["status"] == "done"
    assert result.output["done_today"] == 1
    assert result.output["summary"]
    assert result.views[0].component_id == "planner.dayCalendar"
    assert result.undo.capability == "planner.restore_slot"
    assert result.undo.params == {"block_id": block_id, "status": "planned"}

    with pytest.raises(ValueError, match="only planned"):
        await _run(db, sample_user, "planner.complete_slot", CompleteSlotInput(block_id=block_id))


async def test_uncomplete_slot_capability_reopens_and_undoes(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Writing",
        ),
    )
    block_id = created.output["block_id"]
    await _run(db, sample_user, "planner.complete_slot", CompleteSlotInput(block_id=block_id))

    result = await _run(
        db, sample_user, "planner.uncomplete_slot", UncompleteSlotInput(block_id=block_id)
    )

    assert result.output["status"] == "planned"
    assert result.views[0].component_id == "planner.dayCalendar"
    assert result.undo.capability == "planner.restore_slot"
    assert result.undo.params == {"block_id": block_id, "status": "done"}

    with pytest.raises(ValueError, match="only done"):
        await _run(
            db, sample_user, "planner.uncomplete_slot", UncompleteSlotInput(block_id=block_id)
        )


async def test_complete_undo_restores_planned_status(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Writing",
        ),
    )
    block_id = created.output["block_id"]
    result = await _run(
        db, sample_user, "planner.complete_slot", CompleteSlotInput(block_id=block_id)
    )

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )

    assert (await get_slot(db, sample_user.id, block_id)).status == "planned"


async def test_completing_a_recurring_occurrence_echoes_its_rule(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Morning writing",
            recurrence=RecurrenceInput(freq="weekly", weekdays=[0, 1, 2, 3, 4]),
        ),
    )

    result = await _run(
        db,
        sample_user,
        "planner.complete_slot",
        CompleteSlotInput(block_id=created.output["block_id"]),
    )

    recurrence = result.output["slot"]["recurrence"]
    assert recurrence is not None
    assert recurrence["freq"] == "weekly"
    assert recurrence["weekdays"] == [0, 1, 2, 3, 4]
    assert result.output["slot"]["series_id"] is not None


async def test_start_focus_creates_a_session_and_offers_undo(db, sample_user):
    from app.core.effects import begin_effects, drain_effects

    result = await _run(db, sample_user, "planner.start_focus", StartFocusInput())

    assert result.output["already_running"] is False
    assert result.views[0].component_id == "planner.dayCalendar"
    assert result.undo.capability == "planner.undo_focus_start"
    block_id = result.output["block_id"]

    again = await _run(db, sample_user, "planner.start_focus", StartFocusInput())
    assert again.output["already_running"] is True
    assert again.undo is None

    undo = _registry().get("planner.undo_focus_start")
    begin_effects()
    undone = await undo.run(
        _context(db, sample_user), undo.input_schema.model_validate(result.undo.params)
    )
    effects = drain_effects()

    # The capability stays a thin adapter: same output shape, and the domain's
    # `dayPlan` Effect (the forward write's own) is declared on the way out so
    # the client cache reconciles after undoing a focus start.
    assert undone.output == {"block_id": block_id}
    assert effects == [f"dayPlan:{result.output['started_at'][:10]}"]
    assert await get_slot(db, sample_user.id, block_id) is None


async def test_finish_focus_resolves_and_undo_restores_running(db, sample_user):
    started = await _run(db, sample_user, "planner.start_focus", StartFocusInput())
    block_id = started.output["block_id"]

    result = await _run(
        db, sample_user, "planner.finish_focus", FinishFocusInput(block_id=block_id)
    )

    assert result.output["block_id"] == block_id
    assert result.output["elapsed_minutes"] >= 0
    assert result.output["summary"].startswith("Focus ended")
    assert result.views[0].component_id == "planner.sessionResolution"
    assert (await get_slot(db, sample_user.id, block_id)).status == "done"

    # `start_focus` and `finish_focus` describe the same instant, and both use the
    # user's local wall clock — one result must never quote the UTC clock.
    assert result.output["started_at"] == started.output["started_at"]
    block_start = (await get_slot(db, sample_user.id, block_id)).starts_at
    local_start = block_start.replace(tzinfo=UTC).astimezone(ZoneInfo("Asia/Kolkata"))
    assert started.output["started_at"] == local_start.strftime("%Y-%m-%dT%H:%M")

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "in_progress"
    assert restored.ends_at is None


async def test_a_focus_session_with_a_length_is_the_one_jarvis_finishes(db, sample_user):
    """Phone P10 (#577): "start a 25 minute focus session", then "finish my
    focus session" ends that session; undo brings it back running."""
    created = await _run(
        db, sample_user, "planner.start_focus", StartFocusInput(duration_minutes=25)
    )
    block_id = created.output["block_id"]
    planned_end = (await get_slot(db, sample_user.id, block_id)).ends_at
    assert (await get_slot(db, sample_user.id, block_id)).status == "in_progress"

    result = await _run(db, sample_user, "planner.finish_focus", FinishFocusInput())

    assert result.output["block_id"] == block_id
    assert (await get_slot(db, sample_user.id, block_id)).status == "done"

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(result.undo.params)
    )
    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "in_progress"
    assert restored.ends_at == planned_end


async def test_finish_focus_without_a_running_session_is_rejected(db, sample_user):
    with pytest.raises(ValueError, match="No focus session"):
        await _run(db, sample_user, "planner.finish_focus", FinishFocusInput())


async def test_finish_focus_never_ends_a_running_non_focus_block(db, sample_user):
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="meeting",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Errands",
        ),
    )
    block = await get_slot(db, sample_user.id, created.output["block_id"])
    block.status = "in_progress"
    await db.flush()

    with pytest.raises(ValueError, match="No focus session"):
        await _run(db, sample_user, "planner.finish_focus", FinishFocusInput())

    assert (await get_slot(db, sample_user.id, block.id)).status == "in_progress"


async def test_day_calendar_action_and_rest_routes(client, db, sample_user):
    from app.core.auth.service import create_token

    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}
    created = await _run(
        db,
        sample_user,
        "planner.create_slot",
        CreateSlotInput(
            block_type="focus",
            starts_at=datetime(2026, 9, 14, 9, 0),
            ends_at=datetime(2026, 9, 14, 10, 0),
            title="Writing",
        ),
    )
    block_id = created.output["block_id"]

    invoked = await client.post(
        "/api/conversation/actions/invoke",
        headers=headers,
        json={
            "component_id": "planner.dayCalendar",
            "action_id": "complete",
            "params": {"block_id": block_id},
        },
    )
    assert invoked.status_code == 200
    assert invoked.json()["status"] == "executed"
    assert (await get_slot(db, sample_user.id, block_id)).status == "done"

    momentum = await client.get(
        "/api/planner/momentum", headers=headers, params={"date": "2026-09-14"}
    )
    assert momentum.status_code == 200
    body = momentum.json()
    assert body["window_days"] == 7
    assert len(body["days"]) == 7
    assert body["days_shown_up"] >= 1


# --- focus session task links (#335) ---------------------------------------


async def _make_task(db, user_id, title: str, life_area: str = "personal"):
    from app.domains.tasks.models import Task

    task = Task(user_id=user_id, title=title, status="confirmed", life_area=life_area)
    db.add(task)
    await db.flush()
    return task


async def test_start_focus_with_tasks_attaches_and_echoes_them(db, sample_user):
    trip = await _make_task(db, sample_user.id, "Trip planning")
    review = await _make_task(db, sample_user.id, "MR review", life_area="work")

    result = await _run(
        db,
        sample_user,
        "planner.start_focus",
        StartFocusInput(task_ids=[trip.id, review.id]),
    )

    assert result.output["already_running"] is False
    assert set(result.output["task_ids"]) == {trip.id, review.id}
    assert result.undo.capability == "planner.undo_focus_start"
    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.status == "in_progress"
    assert block.ends_at is None
    assert block.title == "Focus session"
    assert {task.id for task in block.tasks} == {trip.id, review.id}


async def test_start_focus_again_with_tasks_adds_to_the_running_session_and_undo_restores(
    db, sample_user
):
    first = await _make_task(db, sample_user.id, "Trip planning")
    second = await _make_task(db, sample_user.id, "Jarvis money improvements")
    started = await _run(
        db, sample_user, "planner.start_focus", StartFocusInput(task_ids=[first.id])
    )

    again = await _run(
        db, sample_user, "planner.start_focus", StartFocusInput(task_ids=[second.id])
    )

    assert again.output["already_running"] is True
    assert again.output["block_id"] == started.output["block_id"]
    assert set(again.output["task_ids"]) == {first.id, second.id}
    assert again.undo.capability == "planner.restore_slot"
    assert set(again.undo.params["task_ids"]) == {first.id}

    restore = _registry().get("planner.restore_slot")
    await restore.run(
        _context(db, sample_user), restore.input_schema.model_validate(again.undo.params)
    )
    block = await get_slot(db, sample_user.id, started.output["block_id"])
    assert block.status == "in_progress"
    assert block.ends_at is None
    assert {task.id for task in block.tasks} == {first.id}
