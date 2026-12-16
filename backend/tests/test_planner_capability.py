"""The planner write Capabilities (Seam 2).

These are the slot writes (`planner.create_slot` / `update_slot` /
`delete_slot`), their hidden restore capabilities, and the session resolution
pair (`planner.complete_slot`, `planner.resolve_session`). The plan-the-day
Capability is gone: the board→Planner handoff is the planner domain's
deterministic `POST /api/planner/suggest` read (pinned in
`tests/domains/test_planner_suggest.py`).
"""

from datetime import UTC, datetime, timedelta
from datetime import date as date_type

import pytest
from pydantic import ValidationError

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    PermissionScope,
)
from app.ai.capabilities.planner import (
    CompleteSlotInput,
    CreateSlotInput,
    DeleteSlotInput,
    ResolveSessionInput,
    ShowDayInput,
    UpdateSlotInput,
)
from app.domains.planner.service import (
    get_session_feedback,
    get_slot,
    list_slots_for_day,
)

# --- Slot + day-plan-decision Capabilities ---------------------------------


def _registry():
    return build_default_registry()


def _context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id, today=date_type.today())


async def _apply_undo(db, sample_user, result):
    """Run the undo Capability a write returned, as the undo route would."""
    undo = _registry().get(result.undo.capability)
    params = undo.input_schema.model_validate(result.undo.params)
    return await undo.run(_context(db, sample_user), params)


async def _create_slot(db, sample_user, **overrides):
    params = {
        "block_type": "focus",
        "starts_at": datetime(2026, 9, 20, 9, 0),
        "ends_at": datetime(2026, 9, 20, 10, 0),
        "title": "Original block",
        "life_area": "work",
    }
    params.update(overrides)
    return (
        await _registry()
        .get("planner.create_slot")
        .run(_context(db, sample_user), CreateSlotInput(**params))
    )


def test_slot_and_plan_capabilities_declare_their_scopes_and_schemas():
    registry = _registry()

    for name in (
        "planner.create_slot",
        "planner.update_slot",
    ):
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.write, name
        assert capability.output_schema is not None, name

    delete_slot = registry.get("planner.delete_slot")
    assert delete_slot.permission_scope is PermissionScope.destructive
    assert delete_slot.output_schema is not None


def test_restore_capabilities_are_registered_but_hidden_from_the_model():
    registry = _registry()

    for name in ("planner.restore_slot", "planner.restore_session"):
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.write, name

    tool_names = {definition["function"]["name"] for definition in registry.tool_definitions()}
    assert "planner__restore_slot" not in tool_names
    assert "planner__restore_session" not in tool_names


def test_slot_capability_input_schemas_require_their_key_fields():
    with pytest.raises(ValidationError):
        CreateSlotInput(block_type="focus")  # missing starts_at/ends_at
    with pytest.raises(ValidationError):
        UpdateSlotInput()  # missing block_id
    with pytest.raises(ValidationError):
        DeleteSlotInput()  # missing block_id


@pytest.mark.asyncio
async def test_create_slot_capability_persists_and_undo_deletes(db, sample_user):
    result = await _create_slot(db, sample_user)

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block is not None
    assert block.status == "planned"
    assert block.title == "Original block"
    assert result.undo.capability == "planner.delete_slot"
    assert result.undo.params == {"block_id": block.id, "scope": "this"}

    await _apply_undo(db, sample_user, result)

    # Undoing a create removes the slot; it is not left behind as a drop.
    assert await get_slot(db, sample_user.id, block.id) is None
    assert (
        await list_slots_for_day(db, sample_user.id, date_type(2026, 9, 20), include_cancelled=True)
        == []
    )


@pytest.mark.asyncio
async def test_a_slot_write_and_the_day_read_report_the_same_local_times(db, sample_user):
    """A write's result and the day read must describe the slot identically.

    Production 2026-10-24: "add a 1.5 hour jarvis focus slot ending now" stored
    the 14:53–16:23 IST slot correctly, but `planner.create_slot` echoed the raw
    UTC (09:23–10:53). The Assistant read that echo as the planner storing the
    wrong times, accused the planner, and then had to retract. Every
    planner-facing datetime is the user's local wall clock, so the write result
    and `planner.show_day` must agree (`sample_user` is Asia/Kolkata).
    """
    created = await _create_slot(
        db,
        sample_user,
        starts_at=datetime(2026, 9, 20, 14, 53),
        ends_at=datetime(2026, 9, 20, 16, 23),
    )

    day = await (
        _registry()
        .get("planner.show_day")
        .run(_context(db, sample_user), ShowDayInput(date="2026-09-20"))
    )

    assert created.output["starts_at"] == "2026-09-20T14:53"
    assert created.output["ends_at"] == "2026-09-20T16:23"
    assert created.output["starts_at"] == day.output["slots"][0]["starts_at"]
    assert created.output["ends_at"] == day.output["slots"][0]["ends_at"]


@pytest.mark.asyncio
async def test_update_slot_capability_changes_fields_and_undo_restores(db, sample_user):
    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]
    original = await get_slot(db, sample_user.id, block_id)
    original_starts = original.starts_at

    result = (
        await _registry()
        .get("planner.update_slot")
        .run(
            _context(db, sample_user),
            UpdateSlotInput(
                block_id=block_id,
                title="Moved block",
                starts_at=datetime(2026, 9, 20, 11, 0),
                ends_at=datetime(2026, 9, 20, 12, 0),
            ),
        )
    )

    updated = await get_slot(db, sample_user.id, block_id)
    assert updated.title == "Moved block"
    assert updated.starts_at != original_starts
    assert result.undo.capability == "planner.restore_slot"
    assert result.undo.params["title"] == "Original block"

    await _apply_undo(db, sample_user, result)

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.title == "Original block"
    assert restored.starts_at == original_starts


@pytest.mark.asyncio
async def test_delete_slot_capability_deletes_and_undo_brings_it_back(db, sample_user):
    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]

    result = (
        await _registry()
        .get("planner.delete_slot")
        .run(_context(db, sample_user), DeleteSlotInput(block_id=block_id))
    )

    assert await get_slot(db, sample_user.id, block_id) is None
    assert result.output["was"] == "planned"
    assert result.undo.capability == "planner.restore_deleted_slot"
    assert result.undo.params == {"block_id": block_id}

    await _apply_undo(db, sample_user, result)

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "planned"
    assert restored.cancellation_reason is None


@pytest.mark.asyncio
async def test_resolve_session_capability_undo_restores_status_and_feedback(db, sample_user):
    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]

    result = (
        await _registry()
        .get("planner.resolve_session")
        .run(
            _context(db, sample_user),
            ResolveSessionInput(block_id=block_id, focus_rating=4, work_rating=3, note="Solid"),
        )
    )

    resolved = await get_slot(db, sample_user.id, block_id)
    assert resolved.status == "done"
    assert await get_session_feedback(db, sample_user.id, block_id) is not None
    assert result.undo is not None
    assert result.undo.capability == "planner.restore_session"
    assert result.undo.params["status"] == "planned"
    assert result.undo.params["had_feedback"] is False

    await _apply_undo(db, sample_user, result)

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "planned"
    assert await get_session_feedback(db, sample_user.id, block_id) is None


@pytest.mark.asyncio
async def test_undo_of_a_slot_completion_declares_the_day_effect(db, sample_user):
    """A status-only restore runs the slot write's obligations.

    Completing a slot emits ``dayPlan``/``momentum``; the inverse previously
    skipped ``update_slot`` and emitted nothing, so the client kept a stale day.
    """
    from app.core.effects import begin_effects, drain_effects

    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]
    result = (
        await _registry()
        .get("planner.complete_slot")
        .run(_context(db, sample_user), CompleteSlotInput(block_id=block_id))
    )

    begin_effects()
    await _apply_undo(db, sample_user, result)
    effects = drain_effects()

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "planned"
    assert any(token.startswith("dayPlan:") for token in effects)


@pytest.mark.asyncio
async def test_undo_of_a_session_resolution_declares_day_and_momentum_effects(db, sample_user):
    """Resolving a session emits momentum; its inverse must too."""
    from app.core.effects import begin_effects, drain_effects

    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]
    result = (
        await _registry()
        .get("planner.resolve_session")
        .run(
            _context(db, sample_user),
            ResolveSessionInput(block_id=block_id, focus_rating=4, work_rating=3, note="Solid"),
        )
    )

    begin_effects()
    await _apply_undo(db, sample_user, result)
    effects = drain_effects()

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "planned"
    assert any(token.startswith("dayPlan:") for token in effects)
    assert any(token.startswith("momentum:") for token in effects)


async def test_update_slot_attaches_tasks_to_a_running_session(db, sample_user):
    """A running focus session takes task links through the ordinary update (#335)."""
    from app.domains.planner.service import start_focus_session
    from app.domains.tasks.models import Task

    trip = Task(user_id=sample_user.id, title="Trip planning", status="confirmed")
    review = Task(user_id=sample_user.id, title="MR review", status="confirmed", life_area="work")
    db.add_all([trip, review])
    await db.flush()
    block, _ = await start_focus_session(db, sample_user.id)

    result = (
        await _registry()
        .get("planner.update_slot")
        .run(
            _context(db, sample_user),
            UpdateSlotInput(block_id=block.id, task_ids=[trip.id, review.id]),
        )
    )

    assert result.output["status"] == "in_progress"
    assert result.output["ends_at"] is None
    assert set(result.output["task_ids"]) == {trip.id, review.id}
    assert result.output["title"] == "Focus session"
    assert result.undo.capability == "planner.restore_slot"


@pytest.mark.asyncio
async def test_show_day_reports_the_running_focus_session_apart_from_planned_blocks(
    db, sample_user
):
    """#577: "is a focus session running?" answers from `running_focus`, not from an
    old planned block. A planned focus slot is never reported as running."""
    from app.domains.planner.service import start_focus_session

    show = _registry().get("planner.show_day")
    ctx = _context(db, sample_user)

    idle = await show.run(ctx, ShowDayInput())
    assert idle.output["running_focus"] is None

    await _create_slot(db, sample_user, starts_at=datetime(2026, 9, 20, 22, 46))
    await db.commit()
    still_idle = await show.run(ctx, ShowDayInput(date="2026-09-20"))
    assert still_idle.output["running_focus"] is None
    assert {s["status"] for s in still_idle.output["slots"]} == {"planned"}

    block, _ = await start_focus_session(db, sample_user.id)
    await db.commit()
    other_day = await show.run(ctx, ShowDayInput(date="2026-09-20"))
    running = other_day.output["running_focus"]
    assert running["block_id"] == block.id
    assert running["elapsed_minutes"] == 0
    assert running["started_at"]


# --- "Start a 25 minute focus session" starts THE running session (#577 FIX-H) --


async def _run(db, sample_user, name, **params):
    capability = _registry().get(name)
    return await capability.run(
        _context(db, sample_user), capability.input_schema.model_validate(params)
    )


async def _running_id(db, sample_user):
    from app.domains.planner.service import get_running_focus

    running = await get_running_focus(db, sample_user.id)
    return running.id if running is not None else None


@pytest.mark.asyncio
async def test_start_focus_with_a_length_starts_the_running_session_with_a_planned_end(
    db, sample_user
):
    result = await _run(db, sample_user, "planner.start_focus", duration_minutes=25)

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.status == "in_progress"
    assert block.ends_at - block.starts_at == timedelta(minutes=25)
    assert result.output["already_running"] is False
    assert result.output["ends_at"]
    assert await _running_id(db, sample_user) == block.id


@pytest.mark.parametrize(
    "start_offset",
    [
        pytest.param("floor", id="start-is-now-rounded-down-to-the-minute"),
        pytest.param("plus-one", id="start-is-the-next-minute"),
    ],
)
@pytest.mark.parametrize("capability", ["planner.create_slot", "planner.create_focus_session"])
@pytest.mark.asyncio
async def test_a_focus_window_starting_now_is_the_running_session(
    db, sample_user, capability, start_offset
):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    starts_at = now if start_offset == "floor" else now + timedelta(minutes=1)
    params = {"starts_at": starts_at, "ends_at": starts_at + timedelta(minutes=25)}
    if capability == "planner.create_slot":
        params["block_type"] = "focus"
    else:
        params["duration_minutes"] = 25

    result = await _run(db, sample_user, capability, **params)

    assert result.output["status"] == "in_progress"
    assert await _running_id(db, sample_user) == result.output["block_id"]
    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block.ends_at > block.starts_at
    assert block.starts_at.replace(tzinfo=UTC) <= datetime.now(UTC)


@pytest.mark.parametrize("capability", ["planner.create_slot", "planner.create_focus_session"])
@pytest.mark.asyncio
async def test_a_focus_block_at_a_later_time_stays_planned(db, sample_user, capability):
    starts_at = datetime.now(UTC) + timedelta(hours=2)
    params = {"starts_at": starts_at, "ends_at": starts_at + timedelta(minutes=25)}
    if capability == "planner.create_slot":
        params["block_type"] = "focus"

    result = await _run(db, sample_user, capability, **params)

    assert result.output["status"] == "planned"
    assert await _running_id(db, sample_user) is None


@pytest.mark.asyncio
async def test_starting_focus_with_a_length_while_one_runs_keeps_the_running_one(db, sample_user):
    from app.domains.planner.service import start_focus_session

    running, _ = await start_focus_session(db, sample_user.id)

    started = await _run(db, sample_user, "planner.start_focus", duration_minutes=25)
    assert started.output["already_running"] is True
    assert started.output["block_id"] == running.id
    assert (await get_slot(db, sample_user.id, running.id)).ends_at is None

    now = datetime.now(UTC)
    slot = await _run(
        db,
        sample_user,
        "planner.create_slot",
        block_type="focus",
        starts_at=now,
        ends_at=now + timedelta(minutes=25),
    )
    assert slot.output["status"] == "planned"
    assert await _running_id(db, sample_user) == running.id
