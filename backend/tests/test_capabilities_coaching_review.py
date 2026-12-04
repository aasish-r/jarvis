"""The weekly-review Capability (#188): read the draft, advance one step.

The capability never invents a step: it reads the server-owned draft and refuses
to skip ahead.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.capabilities.coaching import (
    ReviewAdvance,
    ReviewWeekInput,
    review_week_capability,
)
from app.ai.capabilities.contract import CapabilityContext
from app.core.time import today as user_today
from app.domains.coaching.review import _default_review_week


def _ctx(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date(2026, 3, 4))


async def _current_week_start(db, user_id: str) -> date:
    return _default_review_week(await user_today(db, user_id))


def test_the_review_capability_is_declared_as_write():
    assert review_week_capability.name == "coaching.review_week"
    assert review_week_capability.permission_scope.value == "write"
    assert review_week_capability.input_schema is ReviewWeekInput
    assert review_week_capability.output_schema is not None


async def test_the_capability_reads_the_current_draft(db, sample_user):
    result = await review_week_capability.run(_ctx(db, sample_user), ReviewWeekInput())

    assert result.output["step"] == 1
    assert (
        result.output["week_start"] == (await _current_week_start(db, sample_user.id)).isoformat()
    )
    assert set(result.output["numbers"]) == {"planned", "done", "dropped", "open"}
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


async def test_the_view_reports_a_suggested_change_apart_from_the_chosen_one(db, sample_user):
    """A focus pattern's proposed change is a suggestion: step 3 still needs an answer."""
    from app.domains.coaching.review_models import CoachWeeklyReview

    week = await _current_week_start(db, sample_user.id)
    db.add(
        CoachWeeklyReview(
            user_id=sample_user.id,
            week_start=week,
            step=2,
            numbers={"planned": 0, "done": 0, "dropped": 0, "open": 0},
            pattern={
                "statement": "Instagram broke 4 of your last 6 focus blocks.",
                "sample_size": 6,
                "source": {"kind": "breaker_app", "measure": "app_breaks", "subject": "Instagram"},
                "proposed_change": "Log out of Instagram before each block.",
            },
        )
    )
    await db.flush()

    at_two = await review_week_capability.run(_ctx(db, sample_user), ReviewWeekInput())
    assert at_two.output["step"] == 2
    assert at_two.output["change"] is None
    assert at_two.output["suggested_change"] == "Log out of Instagram before each block."

    at_three = await review_week_capability.run(
        _ctx(db, sample_user), ReviewWeekInput(advance=ReviewAdvance(step=2))
    )
    assert at_three.output["change"] is None
    assert "suggestion" in at_three.output["next_step"]

    at_four = await review_week_capability.run(
        _ctx(db, sample_user),
        ReviewWeekInput(advance=ReviewAdvance(step=3, answer={"change": "Phone in a drawer"})),
    )
    assert at_four.output["change"] == "Phone in a drawer"
    assert at_four.output["suggested_change"] is None
