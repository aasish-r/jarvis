"""The weekly-review Capability (#188): read the draft, advance one step.

The review is ordinary weekly language ("review my week", "the weekly WOOP"), so
it is routing-scoped rather than always available. The capability never invents
a step: it reads the server-owned draft and refuses to skip ahead.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.coaching import (
    ReviewAdvance,
    ReviewWeekInput,
    review_week_capability,
)
from app.ai.capabilities.contract import CapabilityContext, CapabilityRegistry
from app.ai.capabilities.routing import CapabilityRouter
from app.core.time import today as user_today
from app.core.time import week_span


def _registry() -> CapabilityRegistry:
    by_name = {capability.name: capability for capability in build_default_registry().all()}
    by_name[review_week_capability.name] = review_week_capability
    return CapabilityRegistry(list(by_name.values()))


def _ctx(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date(2026, 3, 4))


def _exposed(message: str) -> set[str]:
    decision = CapabilityRouter().route(message, _registry())
    return {capability.name for capability in decision.capabilities}


async def _current_week_start(db, user_id: str) -> date:
    return week_span(await user_today(db, user_id))[0] - timedelta(days=7)


def test_the_review_capability_is_declared_as_write_and_routing_scoped():
    assert review_week_capability.name == "coaching.review_week"
    assert review_week_capability.permission_scope.value == "write"
    assert review_week_capability.always_available is False
    assert review_week_capability.route_tokens >= {
        "week",
        "review",
        "weekly",
        "woop",
        "behaviour",
        "anchor",
    }
    assert review_week_capability.input_schema is ReviewWeekInput
    assert review_week_capability.output_schema is not None


def test_the_review_routes_on_weekly_and_woop_language():
    for message in ("review my week", "let's do the weekly woop", "set my behaviour anchor"):
        assert "coaching.review_week" in _exposed(message)


async def test_the_capability_reads_the_current_draft(db, sample_user):
    result = await review_week_capability.run(_ctx(db, sample_user), ReviewWeekInput())

    assert result.output["step"] == 1
    assert (
        result.output["week_start"] == (await _current_week_start(db, sample_user.id)).isoformat()
    )
    assert set(result.output["numbers"]) == {"planned", "kept", "moved", "dropped", "open"}
    assert result.output["next_step"]


async def test_the_capability_advances_one_step_and_refuses_to_skip(db, sample_user):
    await review_week_capability.run(
        _ctx(db, sample_user),
        ReviewWeekInput(advance=ReviewAdvance(step=1)),
    )

    with pytest.raises(ValueError):
        await review_week_capability.run(
            _ctx(db, sample_user),
            ReviewWeekInput(advance=ReviewAdvance(step=3, answer={"change": "Too early"})),
        )


async def test_the_capability_completes_the_review(db, sample_user):
    week_start = await _current_week_start(db, sample_user.id)
    for step, answer in (
        (1, {}),
        (2, {}),
        (3, {"change": "Run before work"}),
        (
            4,
            {
                "text": "Run twice this week",
                "anchor": "After my morning coffee",
                "bad_day_minimum": "Ten minutes counts",
                "if_then": "If it rains, use the treadmill",
            },
        ),
    ):
        result = await review_week_capability.run(
            _ctx(db, sample_user),
            ReviewWeekInput(
                week_start=week_start,
                advance=ReviewAdvance(step=step, answer=answer),
            ),
        )

    assert result.output["step"] == 5
    assert result.output["behaviour"]["anchor"] == "After my morning coffee"
    assert result.output["commitment"]["what"] == "Run twice this week"
