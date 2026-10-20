from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from app.ai.day_planner import DayPlanner, _format_guidelines
from app.ai.guideline_evaluator import (
    audit_generic_reality,
    validate_generic_plan,
)
from app.ai.schemas import ProposedBlock
from app.domains.planner.compute_day import _evaluate_guidelines
from app.domains.planner.schemas import GenericProgress, GuidelineProgressOut

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "generic_guideline@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test User",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


# ---- API Tests ----


@pytest.mark.asyncio
async def test_create_generic_guideline_api(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "text": "Do not schedule deep work after 6 PM",
            "is_hard": True,
            "dow_mask": "MTWTF--",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["kind"] == "generic"
    assert body["is_hard"] is True
    assert body["dow_mask"] == "MTWTF--"
    assert body["status"] == "active"
    assert body["params"]["text"] == "Do not schedule deep work after 6 PM"


# ---- Unit Tests for GuidelineEvaluator ----


@pytest.mark.asyncio
async def test_validate_generic_plan_evaluator():
    from app.ai.guideline_evaluator import (
        GenericPlanValidationResponse,
        GenericViolationLLMResponse,
    )

    # Mock LLM Client
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(
        return_value=GenericPlanValidationResponse(
            violations=[
                GenericViolationLLMResponse(
                    guideline_id="g-1",
                    block_index=1,
                    reason="Violated because you scheduled deep work at 7 PM",
                )
            ]
        )
    )

    proposed_blocks = [
        ProposedBlock(
            starts_at="09:00",
            ends_at="10:00",
            block_type="task",
            effort_category="deep_work",
            reasoning="test",
        ),
        ProposedBlock(
            starts_at="19:00",
            ends_at="20:00",
            block_type="task",
            effort_category="deep_work",
            reasoning="test",
        ),
    ]

    generic_guidelines = [
        GuidelineProgressOut(
            guideline_id="g-1",
            kind="generic",
            is_hard=True,
            dow_applies_today=True,
            generic=GenericProgress(text="Do not schedule deep work after 6 PM"),
        )
    ]

    violations = await validate_generic_plan(mock_llm, proposed_blocks, generic_guidelines)
    assert len(violations) == 1
    assert violations[0].gcal_event_id == "g-1"
    assert violations[0].time_block_id == "1"
    assert violations[0].summary == "Do not schedule deep work after 6 PM"
    assert violations[0].reason == "Violated because you scheduled deep work at 7 PM"


@pytest.mark.asyncio
async def test_audit_generic_reality_evaluator():
    from app.ai.guideline_evaluator import GenericRealityAuditResponse, GenericRealityGuidelineAudit

    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(
        return_value=GenericRealityAuditResponse(
            audits=[
                GenericRealityGuidelineAudit(
                    guideline_id="g-2", status="violated", reasoning="You slept less than 7 hours."
                )
            ]
        )
    )

    day_blocks = [
        SimpleNamespace(
            starts_at=datetime(2026, 7, 4, 9, 0),
            ends_at=datetime(2026, 7, 4, 10, 0),
            title="Work",
            block_type="task",
            effort_category="deep_work",
            status="planned",
            notes=None,
        )
    ]

    sleep_log = SimpleNamespace(
        bed_time=time(23, 0),
        wake_time=time(5, 0),
        quality_score=60,
        nap_minutes=0,
        notes="Felt tired",
    )

    generic_guidelines = [
        SimpleNamespace(
            id="g-2",
            kind="generic",
            is_hard=False,
            dow_mask="MTWTFSS",
            params={"text": "Get at least 7 hours of sleep"},
        )
    ]

    audit_results = await audit_generic_reality(mock_llm, day_blocks, sleep_log, generic_guidelines)
    assert "g-2" in audit_results
    assert audit_results["g-2"]["status"] == "violated"
    assert audit_results["g-2"]["reasoning"] == "You slept less than 7 hours."


# ---- Format Guidelines Test ----


def test_format_generic_guidelines():
    guidelines = [
        GuidelineProgressOut(
            guideline_id="g-1",
            kind="generic",
            is_hard=True,
            dow_applies_today=True,
            generic=GenericProgress(text="No caffeine after 2 PM"),
        )
    ]
    formatted = _format_guidelines(guidelines)
    assert "- [HARD] No caffeine after 2 PM" in formatted


# ---- DayPlanner Integration Test ----


@pytest.mark.asyncio
async def test_day_planner_generic_guideline_validation():
    from app.ai.guideline_evaluator import (
        GenericViolationLLMResponse,
    )
    from app.domains.planner.schemas import DayPlan

    # Mock Planner LLM call return
    mock_llm = MagicMock()

    async def fake_complete(prompt, response_model, system_prompt=None, temperature=None):
        if response_model.__name__ == "ProposedDayPlan":
            return response_model(
                blocks=[
                    ProposedBlock(
                        starts_at="19:00",
                        ends_at="20:00",
                        block_type="task",
                        effort_category="deep_work",
                        reasoning="violating session",
                    )
                ],
                skipped_tasks=[],
                plan_summary="Plan that violates caffeine limit",
            )
        elif response_model.__name__ == "GenericPlanValidationResponse":
            return response_model(
                violations=[
                    GenericViolationLLMResponse(
                        guideline_id="g-1",
                        block_index=0,
                        reason="Deep work session at 7 PM violates the guideline.",
                    )
                ]
            )
        return None

    mock_llm.complete = AsyncMock(side_effect=fake_complete)
    mock_llm.model = "test-model"

    planner = DayPlanner(mock_llm)

    day_plan = DayPlan(
        date=date(2026, 7, 4),
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=[],
        guidelines=[
            GuidelineProgressOut(
                guideline_id="g-1",
                kind="generic",
                is_hard=True,
                dow_applies_today=True,
                generic=GenericProgress(text="No work after 6 PM"),
            )
        ],
        digital_wellbeing={
            "segments": [],
            "focus_block_compliance": [],
            "focus_summary": {
                "today_focus_minutes": 0,
                "in_block_distraction_minutes": 0,
                "blocks": [],
            },
        },
    )

    with (
        patch("app.ai.day_planner._get_recent_sleep", new=AsyncMock(return_value=None)),
        patch("app.ai.day_planner._get_recent_feedback", new=AsyncMock(return_value=None)),
        patch("app.ai.day_planner._get_active_learnings_context", new=AsyncMock(return_value=None)),
        patch("app.ai.day_planner.log_llm_call", new=AsyncMock()),
        patch("app.ai.day_planner.user_tz", new=AsyncMock(return_value=ZoneInfo("UTC"))),
    ):
        result = await planner.generate(db=AsyncMock(), user_id="u-1", day_plan=day_plan)

        # Should fail validation because guideline is hard and was violated
        assert result["error"] is True
        assert result["attempts"] == 3  # hit max attempts due to validation failures


# ---- Compute Day Integration Test ----


@pytest.mark.asyncio
async def test_compute_day_evaluates_generic_guidelines(db, sample_user):
    from zoneinfo import ZoneInfo

    from app.ai.guideline_evaluator import GenericRealityAuditResponse, GenericRealityGuidelineAudit
    from app.domains.guidelines.service import create_guideline
    from app.domains.sleep.models import SleepLog

    # Create active generic guideline for user
    g = await create_guideline(
        db,
        sample_user.id,
        {
            "text": "Sleep before midnight",
            "is_hard": False,
            "dow_mask": "MTWTFSS",
        },
    )

    # Create sleep log for today
    today = date(2026, 7, 4)
    sleep = SleepLog(
        user_id=sample_user.id,
        date=today,
        bed_time=time(23, 30),
        wake_time=time(7, 0),
        quality_score=85,
        status="confirmed",
    )
    db.add(sleep)
    await db.commit()

    # Mock LLM audit response
    mock_audit_response = GenericRealityAuditResponse(
        audits=[
            GenericRealityGuidelineAudit(
                guideline_id=g.id,
                status="compliant",
                reasoning="Slept at 11:30 PM, which is before midnight.",
            )
        ]
    )

    with (
        patch(
            "app.ai.guideline_evaluator.LiteLLMClient.complete",
            new=AsyncMock(return_value=mock_audit_response),
        ),
        patch("app.domains.planner.compute_day.list_slots_for_day", new=AsyncMock(return_value=[])),
        patch("app.domains.planner.compute_day.gcal_list_events", new=AsyncMock(return_value=[])),
    ):
        # We call the modified _evaluate_guidelines
        results = await _evaluate_guidelines(
            db, sample_user.id, today, day_blocks=[], gcal_events=[], tz=ZoneInfo("UTC")
        )

        assert len(results) == 1
        res = results[0]
        assert res.guideline_id == g.id
        assert res.kind == "generic"
        assert res.generic.text == "Sleep before midnight"
        assert len(res.rule_violations) == 0
