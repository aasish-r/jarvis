"""Seam 2: the planning Capability.

`planner.plan_day` wraps the existing AI day-planner service (which runs its own
model reasoning) and surfaces the validated proposal as a `planner.dayPlan` View
Component. These tests script the planner's model so no real LLM is called, then
assert the surfaced view and that a proposed block commits through the normal
slot-creation path.
"""

from datetime import date as date_type

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import (
    CapabilityContext,
    ModelTier,
    PermissionScope,
)
from app.ai.capabilities.planner import PlanDayInput
from app.domains.planner.schemas import SlotCreateRequest
from app.domains.planner.service import create_slot, list_slots_for_day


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


def test_plan_day_capability_declares_its_scope_and_tier():
    capability = build_default_registry().get("planner.plan_day")

    assert capability is not None
    assert capability.permission_scope is PermissionScope.read
    assert capability.model_tier is ModelTier.capable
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
