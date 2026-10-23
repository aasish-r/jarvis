"""Board handoff through `POST /api/planner/ai-plan` (#4, round 2).

The Planner's auto-plan flow accepts the board's ordered TODAY ids, keeps that
sequence as the suggested one and never writes a slot by itself.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task

DAY = date(2026, 10, 24)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


class _FakePlanner:
    """Captures the DayPlan the route hands to the real planner."""

    def __init__(self, captured: list, llm=None):
        self._captured = captured

    async def generate_from_db(self, db, user_id, day_plan, planning_answer=None):
        self._captured.append(day_plan)
        return {"error": True, "attempts": 0, "violations": []}


@pytest.fixture
def captured_plans(monkeypatch):
    captured: list = []
    monkeypatch.setattr(
        "app.ai.day_planner.DayPlanner", lambda llm=None: _FakePlanner(captured, llm)
    )
    monkeypatch.setattr("app.ai.llm.get_llm_client", lambda model=None: object())
    return captured


async def _task(db, user_id: str, title: str, **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _plan(client, user_id: str, **body):
    return await client.post(
        "/api/planner/ai-plan", headers=_headers(user_id), json={"date": DAY.isoformat(), **body}
    )


async def test_ordered_task_ids_reach_the_planner_context(client, db, sample_user, captured_plans):
    first = await _task(db, sample_user.id, "First card")
    second = await _task(db, sample_user.id, "Second card")
    scheduled_today = await _task(
        db, sample_user.id, "Scheduled today", status="scheduled", scheduled_date=DAY
    )

    response = await _plan(
        client,
        sample_user.id,
        task_ids=[second.id, scheduled_today.id, first.id],
    )

    assert response.status_code == 200, response.text
    assert len(captured_plans) == 1
    day_plan = captured_plans[0]
    assert [task.id for task in day_plan.unscheduled_tasks] == [
        second.id,
        scheduled_today.id,
        first.id,
    ]
    assert day_plan.preferred_task_order == [second.id, scheduled_today.id, first.id]
    assert (await db.execute(select(TimeBlock))).scalars().all() == []


async def test_absent_task_ids_leave_the_planner_behaviour_unchanged(
    client, db, sample_user, captured_plans
):
    one = await _task(db, sample_user.id, "One")
    two = await _task(db, sample_user.id, "Two")

    response = await _plan(client, sample_user.id)

    assert response.status_code == 200, response.text
    day_plan = captured_plans[0]
    assert day_plan.preferred_task_order is None
    assert {task.id for task in day_plan.unscheduled_tasks} >= {one.id, two.id}


async def test_a_foreign_or_unknown_task_id_is_422_and_writes_nothing(
    client, db, sample_user, captured_plans
):
    from app.core.models import User

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await _task(db, other.id, "Not yours")
    await _task(db, sample_user.id, "Mine")

    for task_id in (foreign.id, "does-not-exist"):
        response = await _plan(client, sample_user.id, task_ids=[task_id])
        assert response.status_code == 422, (task_id, response.text)

    assert captured_plans == []
    assert (await db.execute(select(TimeBlock))).scalars().all() == []


async def test_duplicate_ids_are_collapsed_and_keep_the_first_position(
    client, db, sample_user, captured_plans
):
    one = await _task(db, sample_user.id, "One")
    two = await _task(db, sample_user.id, "Two")

    response = await _plan(client, sample_user.id, task_ids=[two.id, one.id, two.id])

    assert response.status_code == 200, response.text
    assert [task.id for task in captured_plans[0].unscheduled_tasks] == [two.id, one.id]
