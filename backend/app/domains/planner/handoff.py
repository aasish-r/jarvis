"""The board's ordered task handoff into a day plan (#4, round 2).

Both entry points share one selection: the `planner.plan_day` Capability and
`POST /api/planner/ai-plan` accept optional ordered task ids from the board and
narrow the computed ``DayPlan`` to them, keeping the user's sequence as the
suggested one. The helper lives in the planner domain so a REST route can use it
without importing the AI capability layer.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.planner.schemas import DayPlan, TaskSummaryOut
from app.domains.tasks import service as tasks_service


async def select_tasks_in_order(
    db: AsyncSession, user_id: str, day_plan: DayPlan, task_ids: list[str]
) -> DayPlan:
    """Narrow a day's candidates to the user's ordered board selection.

    The board hands over TODAY's ids in manual order, so the order is the
    suggested sequence rather than something the planner re-derives. Tasks
    already attached to a planned block are not candidates; an unknown or
    foreign id is a ``LookupError`` (a 4xx at both surfaces), never a silently
    dropped selection. No slot is written.
    """
    on_planned_blocks = {
        task.id for block in day_plan.scheduled_blocks for task in (block.tasks or [])
    }
    selected: list[TaskSummaryOut] = []
    seen: set[str] = set()
    for task_id in task_ids:
        if task_id in seen or task_id in on_planned_blocks:
            continue
        task = await tasks_service.get_task(db, user_id, task_id)
        if task is None:
            raise LookupError(f"Task not found: {task_id}")
        seen.add(task_id)
        selected.append(TaskSummaryOut.model_validate(task))
    day_plan.unscheduled_tasks = selected
    day_plan.preferred_task_order = [task.id for task in selected]
    return day_plan
