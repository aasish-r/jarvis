"""Read Capabilities over the tasks domain.

Thin wrappers over `app.domains.tasks.service`; no domain logic lives here.
"""

from datetime import date

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    ViewReference,
)
from app.domains.tasks import service as tasks_service


class ListTasksInput(BaseModel):
    status: str | None = Field(
        default=None,
        description=(
            "Optional status filter: 'open' for everything not done, or one of "
            "'confirmed', 'scheduled', 'in_progress', 'done', 'skipped'."
        ),
    )
    priority: int | None = Field(default=None, ge=1, le=5, description="Optional priority 1-5.")


class TaskSummary(BaseModel):
    id: str
    title: str
    status: str
    priority: int
    life_area: str
    due_date: date | None = None
    scheduled_date: date | None = None
    estimated_minutes: int | None = None


class ListTasksOutput(BaseModel):
    tasks: list[TaskSummary]


async def _run(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ListTasksInput)
    tasks = await tasks_service.list_tasks(
        context.db, context.user_id, status=params.status, priority=params.priority
    )
    summaries = [
        TaskSummary(
            id=task.id,
            title=task.title,
            status=task.status,
            priority=task.priority,
            life_area=task.life_area,
            due_date=task.due_date,
            scheduled_date=task.scheduled_date,
            estimated_minutes=task.estimated_minutes,
        )
        for task in tasks
    ]
    output = ListTasksOutput(tasks=summaries)
    payload = output.model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id="tasks.list",
                title="Task list",
                params={"tasks": payload["tasks"]},
            )
        ],
    )


list_tasks_capability = Capability(
    name="tasks.list",
    description=(
        "List the user's tasks, optionally filtered by status or priority. "
        "Use this whenever the user asks to see, find, or review their tasks."
    ),
    input_schema=ListTasksInput,
    output_schema=ListTasksOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run,
)
