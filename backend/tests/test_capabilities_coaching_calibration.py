"""The ``coaching.calibration`` Capability (#193).

The Capability is the model-facing read of the coach's own error: both readouts,
their sample sizes, the exact wrongness rules and no score. The runs are
exercised against the real test database, and routing is asserted because
"calibration", "forecast", "estimate" and "accuracy" are ordinary questions the
coach namespace must answer.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.coaching import (
    CalibrationInput,
    calibration_capability,
)
from app.ai.capabilities.contract import CapabilityContext, CapabilityRegistry, PermissionScope
from app.ai.capabilities.routing import CapabilityRouter
from app.domains.coaching.calibration import (
    COMMITMENT_CONFIDENCE_FORECAST,
    TASK_DURATION_FORECAST,
)
from app.domains.coaching.models import Commitment
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 10, 20)


def _registry() -> CapabilityRegistry:
    """The product registry with this lane's Capability merged in by name.

    Merge-by-name keeps the file valid both before and after the Lead wires the
    import into ``app/ai/capabilities/__init__.py``.
    """
    by_name = {capability.name: capability for capability in build_default_registry().all()}
    by_name[calibration_capability.name] = calibration_capability
    return CapabilityRegistry(list(by_name.values()))


def _ctx(db, user, *, today: date = TODAY) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=today)


def _local(day: date, hour: int = 9) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=IST).astimezone(UTC)


async def _sample(db, user_id: str, *, estimated_minutes: int, actual_minutes: int) -> None:
    task = Task(
        user_id=user_id,
        title="Deep work",
        status="done",
        estimated_minutes=estimated_minutes,
        completed_at=datetime.combine(TODAY, time(12), tzinfo=IST)
        .astimezone(UTC)
        .replace(tzinfo=None),
    )
    start = _local(TODAY)
    block = TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=actual_minutes),
        status="done",
    )
    db.add(task)
    db.add(block)
    block.tasks.append(task)
    await db.flush()


async def _commitment(db, user_id: str, *, confidence: int, status: str) -> None:
    db.add(
        Commitment(
            user_id=user_id,
            what="Run twice this week",
            origin="conversation",
            check_back_at=TODAY,
            status=status,
            reason=None if status == "kept" else "capacity",
            confidence=confidence,
        )
    )
    await db.flush()


def _exposed(message: str) -> set[str]:
    decision = CapabilityRouter().route(message, _registry())
    return {capability.name for capability in decision.capabilities}


# --- declaration -------------------------------------------------------------


def test_the_capability_is_a_read_in_the_coaching_namespace():
    assert calibration_capability.name == "coaching.calibration"
    assert calibration_capability.namespace == "coaching"
    assert calibration_capability.permission_scope is PermissionScope.read
    assert calibration_capability.always_available is False
    assert calibration_capability.input_schema is CalibrationInput
    assert calibration_capability.output_schema is not None


# --- runs --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_data_returns_two_honest_readouts(db, sample_user):
    result = await calibration_capability.run(_ctx(db, sample_user), CalibrationInput())

    duration = result.output["task_duration"]
    confidence = result.output["confidence"]
    assert duration["forecast"] == TASK_DURATION_FORECAST
    assert duration["sample_size"] == 0
    assert duration["median_actual_over_planned"] is None
    assert duration["wrong_count"] == 0
    assert "more than 50%" in duration["definition"]
    assert confidence["forecast"] == COMMITMENT_CONFIDENCE_FORECAST
    assert confidence["sample_size"] == 0
    assert confidence["median_actual_over_planned"] is None
    assert "self-reported" in confidence["definition"]
    # No score, target or kept-rate ever appears in the payload.
    assert "score" not in str(result.output).lower()
    assert "target" not in str(result.output).lower()
    assert "rate" not in str(result.output).lower()


@pytest.mark.asyncio
async def test_the_capability_returns_both_forecasts_with_their_numbers(db, sample_user):
    await _sample(db, sample_user.id, estimated_minutes=30, actual_minutes=60)
    await _sample(db, sample_user.id, estimated_minutes=40, actual_minutes=40)
    await _commitment(db, sample_user.id, confidence=5, status="dropped")

    result = await calibration_capability.run(_ctx(db, sample_user), CalibrationInput())

    duration = result.output["task_duration"]
    assert duration["sample_size"] == 2
    assert duration["median_actual_over_planned"] == pytest.approx(1.5)
    assert duration["wrong_count"] == 1
    confidence = result.output["confidence"]
    assert confidence["sample_size"] == 1
    assert confidence["wrong_count"] == 1


@pytest.mark.asyncio
async def test_the_since_argument_narrows_the_duration_forecast(db, sample_user):
    await _sample(db, sample_user.id, estimated_minutes=30, actual_minutes=60)

    result = await calibration_capability.run(
        _ctx(db, sample_user), CalibrationInput(since=TODAY + timedelta(days=1))
    )

    assert result.output["task_duration"]["sample_size"] == 0


# --- routing -----------------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    (
        "what's my calibration looking like",
        "how good are your forecasts",
        "how accurate are your estimates",
        "am I good at estimate accuracy for tasks",
    ),
)
def test_calibration_questions_expose_the_capability(message):
    assert "coaching.calibration" in _exposed(message)
