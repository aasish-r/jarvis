from datetime import date, datetime, time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from app.ai.guideline_evaluator import audit_generic_reality
from app.domains.planner.compute_day import _evaluate_guidelines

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
            block_type="focus",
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


# ---- Compute Day Integration Test ----


@pytest.mark.asyncio
async def test_compute_day_evaluates_generic_guidelines(db, sample_user):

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
            "app.ai.llm.LiteLLMClient.complete",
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
