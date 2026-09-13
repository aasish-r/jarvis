"""Seam 2: the planning Capability.

`planner.plan_day` wraps the existing AI day-planner service (which runs its own
model reasoning) and surfaces the validated proposal as a `planner.dayPlan` View
Component. These tests script the planner's model so no real LLM is called, then
assert the surfaced view and that a proposed block commits through the normal
slot-creation path.
"""

from datetime import date as date_type
from datetime import datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    PermissionScope,
)
from app.ai.capabilities.planner import (
    AcceptBlockInput,
    CreateSlotInput,
    DeleteSlotInput,
    PlanDayInput,
    RejectBlockInput,
    ResolveSessionInput,
    UpdateSlotInput,
)
from app.domains.audit.models import AiAuditLog
from app.domains.planner.schemas import SlotCreateRequest
from app.domains.planner.service import (
    create_slot,
    get_session_feedback,
    get_slot,
    list_slots_for_day,
)


class ScriptedPlannerLLM:
    """A planner model that always returns the scripted proposal."""

    model = "scripted-planner"

    def __init__(self, proposal: dict):
        self.proposal = proposal
        self.calls = 0

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.calls += 1
        return response_model.model_validate(self.proposal)


def _proposal(*, starts_at: str = "09:00", ends_at: str = "10:00") -> dict:
    return {
        "blocks": [
            {
                "starts_at": starts_at,
                "ends_at": ends_at,
                "block_type": "focus",
                "effort_category": "deep_work",
                "life_area": "work",
                "task_ids": [],
                "reasoning": "Deep work goes in the morning.",
                "is_existing_move": False,
            }
        ],
        "skipped_tasks": [],
        "plan_summary": "Protect the morning for deep work.",
    }


def test_plan_day_capability_declares_its_scope_and_schema():
    capability = build_default_registry().get("planner.plan_day")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.read
    assert capability.output_schema is not None


@pytest.mark.asyncio
async def test_plan_day_capability_surfaces_a_plan_view(db, sample_user, monkeypatch):
    from app.ai.capabilities import planner as planner_capability

    llm = ScriptedPlannerLLM(_proposal())
    monkeypatch.setattr(planner_capability, "_get_planner_llm", lambda: llm)

    capability = build_default_registry().get("planner.plan_day")
    result = await capability.run(
        CapabilityContext(db=db, user_id=sample_user.id),
        PlanDayInput(),
    )

    assert result.output["error"] is False
    assert result.output["block_count"] == 1
    assert result.output["plan_summary"] == "Protect the morning for deep work."
    assert llm.calls == 1

    assert len(result.views) == 1
    view = result.views[0]
    assert view.component_id == "planner.dayPlan"
    assert view.params["proposal"]["blocks"][0]["starts_at"] == "09:00"
    assert view.params["date"] == result.output["date"]


@pytest.mark.asyncio
async def test_plan_day_defaults_to_the_users_today(db, sample_user, monkeypatch):
    from app.ai.capabilities import planner as planner_capability

    monkeypatch.setattr(
        planner_capability, "_get_planner_llm", lambda: ScriptedPlannerLLM(_proposal())
    )

    capability = build_default_registry().get("planner.plan_day")
    result = await capability.run(CapabilityContext(db=db, user_id=sample_user.id), PlanDayInput())

    assert date_type.fromisoformat(result.output["date"]) is not None


@pytest.mark.asyncio
async def test_plan_day_reports_validation_failure_without_a_view(db, sample_user, monkeypatch):
    from app.ai.capabilities import planner as planner_capability

    # 23:00 is outside the default 08:00-22:00 window, so every attempt violates.
    monkeypatch.setattr(
        planner_capability,
        "_get_planner_llm",
        lambda: ScriptedPlannerLLM(_proposal(starts_at="23:00", ends_at="23:30")),
    )

    capability = build_default_registry().get("planner.plan_day")
    result = await capability.run(CapabilityContext(db=db, user_id=sample_user.id), PlanDayInput())

    assert result.output["error"] is True
    assert result.output["violations"]
    assert result.views == []


@pytest.mark.asyncio
async def test_proposed_block_commits_through_the_slot_creation_path(db, sample_user, monkeypatch):
    from app.ai.capabilities import planner as planner_capability

    monkeypatch.setattr(
        planner_capability, "_get_planner_llm", lambda: ScriptedPlannerLLM(_proposal())
    )

    capability = build_default_registry().get("planner.plan_day")
    result = await capability.run(CapabilityContext(db=db, user_id=sample_user.id), PlanDayInput())
    params = result.views[0].params
    block = params["proposal"]["blocks"][0]
    day = date_type.fromisoformat(params["date"])

    request = SlotCreateRequest(
        block_type=block["block_type"],
        source="ai",
        starts_at=f"{params['date']}T{block['starts_at']}:00",
        ends_at=f"{params['date']}T{block['ends_at']}:00",
        life_area=block["life_area"],
        effort_category=block["effort_category"],
        task_ids=block["task_ids"],
    )
    created = await create_slot(db, sample_user.id, request.model_dump())

    slots = await list_slots_for_day(db, sample_user.id, day)
    assert any(slot.id == created.id for slot in slots)


# --- Slot + day-plan-decision Capabilities ---------------------------------


def _registry():
    return build_default_registry()


def _context(db, sample_user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=sample_user.id)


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


async def _feedback_logs(db, sample_user):
    result = await db.execute(
        select(AiAuditLog).where(
            AiAuditLog.user_id == sample_user.id,
            AiAuditLog.action_type == "day_plan_feedback",
        )
    )
    return list(result.scalars().all())


def test_slot_and_plan_capabilities_declare_their_scopes_and_schemas():
    registry = _registry()

    for name in (
        "planner.create_slot",
        "planner.update_slot",
        "planner.accept_block",
        "planner.reject_block",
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
    with pytest.raises(ValidationError):
        AcceptBlockInput(
            date="2026-09-20",
            block_index=0,
            block_type="focus",
            starts_at=datetime(2026, 9, 20, 9, 0),
        )  # missing ends_at
    with pytest.raises(ValidationError):
        RejectBlockInput(date="2026-09-20")  # missing block_index


@pytest.mark.asyncio
async def test_create_slot_capability_persists_and_undo_cancels(db, sample_user):
    result = await _create_slot(db, sample_user)

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block is not None
    assert block.status == "planned"
    assert block.title == "Original block"
    assert result.undo.capability == "planner.delete_slot"
    assert result.undo.params == {"block_id": block.id}

    await _apply_undo(db, sample_user, result)

    cancelled = await get_slot(db, sample_user.id, block.id)
    assert cancelled.status == "cancelled"
    assert await list_slots_for_day(db, sample_user.id, date_type(2026, 9, 20)) == []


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
async def test_delete_slot_capability_cancels_and_undo_restores(db, sample_user):
    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]

    result = (
        await _registry()
        .get("planner.delete_slot")
        .run(
            _context(db, sample_user),
            DeleteSlotInput(block_id=block_id, reason="Changed plans"),
        )
    )

    cancelled = await get_slot(db, sample_user.id, block_id)
    assert cancelled.status == "cancelled"
    assert cancelled.cancellation_reason == "Changed plans"
    assert result.undo.capability == "planner.restore_slot"
    assert result.undo.params["status"] == "planned"

    await _apply_undo(db, sample_user, result)

    restored = await get_slot(db, sample_user.id, block_id)
    assert restored.status == "planned"
    assert restored.cancellation_reason is None


@pytest.mark.asyncio
async def test_accept_block_capability_creates_the_slot_and_logs_feedback(db, sample_user):
    result = (
        await _registry()
        .get("planner.accept_block")
        .run(
            _context(db, sample_user),
            AcceptBlockInput(
                date="2026-09-20",
                block_index=0,
                block_type="focus",
                starts_at=datetime(2026, 9, 20, 9, 0),
                ends_at=datetime(2026, 9, 20, 10, 0),
                life_area="work",
                effort_category="deep_work",
            ),
        )
    )

    block = await get_slot(db, sample_user.id, result.output["block_id"])
    assert block is not None
    assert block.source == "ai"
    assert result.undo is not None
    assert result.undo.capability == "planner.delete_slot"

    logs = await _feedback_logs(db, sample_user)
    assert len(logs) == 1
    assert logs[0].output_data["action"] == "accept"
    assert logs[0].output_data["block_index"] == 0


@pytest.mark.asyncio
async def test_reject_block_capability_records_feedback_without_a_slot(db, sample_user):
    result = (
        await _registry()
        .get("planner.reject_block")
        .run(
            _context(db, sample_user),
            RejectBlockInput(date="2026-09-20", block_index=2, reason="Too late in the day"),
        )
    )

    assert result.output == {"action": "reject", "block_index": 2, "date": "2026-09-20"}
    assert result.undo is None
    assert await list_slots_for_day(db, sample_user.id, date_type(2026, 9, 20)) == []

    logs = await _feedback_logs(db, sample_user)
    assert len(logs) == 1
    assert logs[0].output_data == {
        "action": "reject",
        "block_index": 2,
        "reason": "Too late in the day",
        "date": "2026-09-20",
    }


@pytest.mark.asyncio
async def test_resolve_session_capability_undo_restores_status_and_feedback(db, sample_user):
    created = await _create_slot(db, sample_user)
    block_id = created.output["block_id"]

    result = (
        await _registry()
        .get("planner.resolve_session")
        .run(
            _context(db, sample_user),
            ResolveSessionInput(
                block_id=block_id, outcome="done", focus_rating=4, work_rating=3, note="Solid"
            ),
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
