"""The board handoff's ordered task selection (#223).

The board sends TODAY's cards in manual order; ``plan_day`` must keep that
sequence instead of applying its weekday priority sort. Absent ``task_ids`` the
planner's existing behaviour is unchanged.
"""

from datetime import date

import pytest

from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.planner import PlanDayInput, _select_tasks_in_order
from app.ai.day_planner import _build_base_prompt
from app.domains.planner.schemas import DayPlan, TaskSummaryOut
from app.domains.tasks.models import Task

DAY = date(2026, 10, 23)  # a Friday, so the weekday re-sort would fire


def _summary(
    task_id: str, title: str, *, life_area: str = "work", priority: int = 3
) -> TaskSummaryOut:
    return TaskSummaryOut(
        id=task_id,
        title=title,
        priority=priority,
        life_area=life_area,
        effort_category=None,
        goal_id=None,
        due_date=None,
        estimated_minutes=None,
        completed_at=None,
    )


def _day_plan(tasks: list[TaskSummaryOut], order: list[str] | None) -> DayPlan:
    return DayPlan.model_construct(
        date=DAY,
        scheduled_blocks=[],
        gcal_events=[],
        unscheduled_tasks=tasks,
        guidelines=[],
        digital_wellbeing=None,
        preferred_task_order=order,
    )


def test_plan_day_input_accepts_an_optional_ordered_selection():
    assert PlanDayInput().task_ids is None
    assert PlanDayInput(task_ids=["b", "a"]).task_ids == ["b", "a"]


def test_prompt_keeps_the_users_sequence_instead_of_weekday_priority():
    # The weekday sort would pull the personal priority-1 card to the front;
    # the handoff order must win instead.
    tasks = [
        _summary("work", "Work item"),
        _summary("personal", "Personal item", life_area="personal", priority=1),
        _summary("second", "Second work item"),
    ]
    chosen = _day_plan(tasks, order=["work", "personal", "second"])

    prompt = _build_base_prompt(chosen, "09:00", "18:00")

    assert "user's intended order" in prompt.lower()
    positions = [
        prompt.index(title) for title in ("Work item", "Personal item", "Second work item")
    ]
    assert positions == sorted(positions)


def test_prompt_still_prioritizes_when_no_order_is_given():
    tasks = [
        _summary("work", "Work item"),
        _summary("personal", "Personal item", life_area="personal", priority=1),
    ]
    prompt = _build_base_prompt(_day_plan(tasks, order=None), "09:00", "18:00")

    assert "intended order" not in prompt.lower()
    assert prompt.index("Personal item") < prompt.index("Work item")


async def test_selected_tasks_keep_the_given_order(db, sample_user):
    tasks = []
    for index in range(3):
        task = Task(user_id=sample_user.id, title=f"Card {index}", status="confirmed")
        db.add(task)
        await db.flush()
        tasks.append(task)

    day_plan = await _select_tasks_in_order(
        CapabilityContext(db=db, user_id=sample_user.id, today=DAY),
        _day_plan([], order=None),
        [tasks[2].id, tasks[0].id],
    )

    assert [task.id for task in day_plan.unscheduled_tasks] == [tasks[2].id, tasks[0].id]
    assert day_plan.preferred_task_order == [tasks[2].id, tasks[0].id]


async def test_selected_tasks_reject_a_foreign_or_unknown_id(db, sample_user):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = Task(user_id=other.id, title="Not yours", status="confirmed")
    db.add(foreign)
    await db.flush()

    context = CapabilityContext(db=db, user_id=sample_user.id, today=DAY)
    for task_id in (foreign.id, "does-not-exist"):
        with pytest.raises(LookupError):
            await _select_tasks_in_order(context, _day_plan([], order=None), [task_id])
