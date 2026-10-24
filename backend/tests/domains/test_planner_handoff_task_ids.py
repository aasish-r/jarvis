"""The board handoff's ordered task selection (#223, round 4).

The board sends TODAY's cards in manual order, and ``POST
/api/planner/suggest`` must present them in that sequence rather than the
tasks domain's priority order. ``select_tasks_in_order`` is the one helper that
narrows a computed day to the handoff; the route-level behaviour is pinned in
``tests/domains/test_planner_suggest.py``.
"""

from datetime import date

import pytest

from app.domains.planner.handoff import select_tasks_in_order
from app.domains.planner.schemas import DayPlan
from app.domains.tasks.models import Task

DAY = date(2026, 10, 23)


def _empty_day_plan() -> DayPlan:
    return DayPlan.model_construct(
        date=DAY,
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=[],
        guidelines=[],
        digital_wellbeing=None,
    )


async def test_selected_tasks_keep_the_given_order(db, sample_user):
    tasks = []
    for index in range(3):
        task = Task(user_id=sample_user.id, title=f"Card {index}", status="confirmed")
        db.add(task)
        await db.flush()
        tasks.append(task)

    day_plan = await select_tasks_in_order(
        db, sample_user.id, _empty_day_plan(), [tasks[2].id, tasks[0].id]
    )

    assert [task.id for task in day_plan.unscheduled_tasks] == [tasks[2].id, tasks[0].id]


async def test_selected_tasks_reject_a_foreign_or_unknown_id(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = Task(user_id=other.id, title="Not yours", status="confirmed")
    db.add(foreign)
    await db.flush()

    for task_id in (foreign.id, "does-not-exist"):
        with pytest.raises(LookupError):
            await select_tasks_in_order(db, sample_user.id, _empty_day_plan(), [task_id])
