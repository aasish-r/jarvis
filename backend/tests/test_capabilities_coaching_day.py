"""The day-loop Capabilities (#182): review, disposition, plan vs actual.

Routing is the point of the routing assertions: these are ordinary day questions
("close my day", "what did I miss yesterday"), so they carry their own vocabulary
and are not ``always_available``. The runs are exercised against the real test
database, and every date comes from the turn's ``context.today``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.coaching import (
    DispositionInput,
    PlanVsActualInput,
    ReviewDayInput,
    disposition_capability,
    plan_vs_actual_capability,
    review_day_capability,
)
from app.ai.capabilities.contract import CapabilityContext, CapabilityRegistry
from app.ai.capabilities.routing import CapabilityRouter
from app.ai.capabilities.views import get_view_component_spec
from app.domains.coaching import dispositions
from app.domains.planner.models import TimeBlock

IST = ZoneInfo("Asia/Kolkata")
# Deliberately not the wall-clock day: a capability reading the server clock
# would report a different date and find no items.
TODAY = date(2026, 3, 4)
YESTERDAY = TODAY - timedelta(days=1)

DAY_CAPABILITIES = (review_day_capability, disposition_capability, plan_vs_actual_capability)


def _registry() -> CapabilityRegistry:
    """The product registry with this lane's Capabilities merged in by name.

    Merge-by-name keeps the file valid both before and after the Lead wires the
    imports into ``app/ai/capabilities/__init__.py``.
    """
    by_name = {capability.name: capability for capability in build_default_registry().all()}
    for capability in DAY_CAPABILITIES:
        by_name[capability.name] = capability
    return CapabilityRegistry(list(by_name.values()))


def _ctx(db, user, *, today: date = TODAY) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=today)


def _local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


def _block(
    user_id: str,
    *,
    day: date = TODAY,
    hour: int = 9,
    minutes: int = 45,
    status: str = "planned",
) -> TimeBlock:
    start = _local(day, hour)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=start.astimezone(UTC),
        ends_at=(start + timedelta(minutes=minutes)).astimezone(UTC),
        status=status,
    )


def _exposed(message: str) -> set[str]:
    decision = CapabilityRouter().route(message, _registry())
    return {capability.name for capability in decision.capabilities}


# --- declarations ------------------------------------------------------------


def test_the_day_loop_capabilities_are_declared_as_expected():
    expected = {
        "coaching.review_day": "read",
        "coaching.disposition": "write",
        "coaching.plan_vs_actual": "read",
    }
    for name, scope in expected.items():
        capability = {c.name: c for c in DAY_CAPABILITIES}[name]
        assert capability.permission_scope.value == scope
        assert capability.always_available is False
        assert capability.input_schema is not None
        assert capability.output_schema is not None


def test_the_day_loop_capabilities_route_on_day_loop_language():
    for message in (
        "close my day",
        "what's still unfinished from yesterday",
        "I want to record a disposition for my missed run",
    ):
        assert "coaching.review_day" in _exposed(message)
        assert "coaching.disposition" in _exposed(message)


def test_plan_vs_actual_routes_on_plan_language():
    assert "coaching.plan_vs_actual" in _exposed("how much of my planned day actually happened")


def test_the_plan_vs_actual_view_component_is_registered_as_a_pane():
    spec = get_view_component_spec("coaching.planVsActual")

    assert spec is not None
    assert spec.form == "pane"


# --- review day --------------------------------------------------------------


async def test_review_day_uses_the_turn_s_today_not_the_server_clock(db, sample_user):
    block = _block(sample_user.id, day=TODAY)
    db.add(block)
    await db.flush()

    result = await review_day_capability.run(_ctx(db, sample_user), ReviewDayInput())

    assert result.output["date"] == TODAY.isoformat()
    assert [item["ref_id"] for item in result.output["items"]] == [block.id]
    assert result.output["unresolved_count"] == 1
    assert result.output["plan_vs_actual"]["planned_minutes"] == 45


async def test_review_day_can_review_another_day(db, sample_user):
    db.add(_block(sample_user.id, day=YESTERDAY, status="missed"))
    db.add(_block(sample_user.id, day=TODAY, status="planned"))
    await db.flush()

    result = await review_day_capability.run(_ctx(db, sample_user), ReviewDayInput(date=YESTERDAY))

    assert result.output["date"] == YESTERDAY.isoformat()
    assert result.output["unresolved_count"] == 1
    assert result.output["items"][0]["status"] == "missed"


async def test_review_day_reports_plan_vs_actual_as_time_not_attention(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()

    result = await review_day_capability.run(_ctx(db, sample_user), ReviewDayInput())

    report = result.output["plan_vs_actual"]
    assert report["away_of_planned_label"] == "away 0 of 45"
    assert "focused" not in str(report).lower()


# --- disposition -------------------------------------------------------------


async def test_disposition_capability_stores_and_returns_the_outcome(db, sample_user):
    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    result = await disposition_capability.run(
        _ctx(db, sample_user),
        DispositionInput(
            ref_type="time_block",
            ref_id=block.id,
            status="done",
            reason="no-cue",
            note="moved the cue",
        ),
    )

    assert result.output["status"] == "done"
    assert result.output["reason"] == "no-cue"
    assert result.output["note"] == "moved the cue"
    assert block.status == "done"


async def test_disposition_capability_rejects_a_reason_off_the_taxonomy(db, sample_user):
    with pytest.raises(ValueError):
        DispositionInput(
            ref_type="time_block",
            ref_id="block-1",
            status="done",
            reason="too-ambitious",
        )


async def test_disposition_capability_makes_a_reason_optional_for_every_outcome(db, sample_user):
    """A reason is optional for moved and dropped alike (#207/#223)."""

    block = _block(sample_user.id)
    db.add(block)
    await db.flush()

    result = await disposition_capability.run(
        _ctx(db, sample_user),
        DispositionInput(
            ref_type="time_block",
            ref_id=block.id,
            status="moved",
        ),
    )
    assert result.output["status"] == "moved"
    assert result.output["reason"] is None

    other = _block(sample_user.id, hour=11)
    db.add(other)
    await db.flush()
    dropped = await disposition_capability.run(
        _ctx(db, sample_user),
        DispositionInput(
            ref_type="time_block",
            ref_id=other.id,
            status="dropped",
        ),
    )
    assert dropped.output["status"] == "dropped"
    assert dropped.output["reason"] is None
    assert other.status == "cancelled"


async def test_disposition_capability_rejects_a_status_outside_the_three(db, sample_user):
    with pytest.raises(ValueError):
        DispositionInput(
            ref_type="time_block",
            ref_id="block-1",
            status="missed",
            reason="capacity",
        )


async def test_disposition_capability_is_owner_scoped(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    block = _block(other.id)
    db.add(block)
    await db.flush()

    with pytest.raises(ValueError, match="not found"):
        await disposition_capability.run(
            _ctx(db, sample_user),
            DispositionInput(
                ref_type="time_block",
                ref_id=block.id,
                status="done",
                reason="capacity",
            ),
        )


# --- plan vs actual ----------------------------------------------------------


async def test_plan_vs_actual_capability_returns_the_report_and_the_pane(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()

    result = await plan_vs_actual_capability.run(_ctx(db, sample_user), PlanVsActualInput())

    assert result.output["date"] == TODAY.isoformat()
    assert result.output["planned_minutes"] == 45
    assert result.output["away_minutes"] == 0
    assert [view.component_id for view in result.views] == ["coaching.planVsActual"]
    assert result.views[0].params == {"date": TODAY.isoformat()}


async def test_plan_vs_actual_capability_defaults_to_the_turn_s_today(db, sample_user):
    db.add(_block(sample_user.id, day=YESTERDAY))
    await db.flush()

    result = await plan_vs_actual_capability.run(
        _ctx(db, sample_user), PlanVsActualInput(date=YESTERDAY)
    )

    assert result.output["date"] == YESTERDAY.isoformat()
    assert result.output["planned_minutes"] == 45


async def test_the_pane_and_the_tool_agree_on_the_numbers(db, sample_user):
    db.add(_block(sample_user.id))
    await db.flush()
    await dispositions.set_disposition(
        db,
        sample_user.id,
        ref_type="time_block",
        ref_id=(await dispositions.list_day_items(db, sample_user.id, TODAY))[0].ref_id,
        status="done",
        reason="no-cue",
    )

    result = await plan_vs_actual_capability.run(_ctx(db, sample_user), PlanVsActualInput())
    review = await review_day_capability.run(_ctx(db, sample_user), ReviewDayInput())

    assert result.output["done_items"] == 1
    assert review.output["plan_vs_actual"]["done_items"] == 1
    assert review.output["unresolved_count"] == 0
