import logging
from datetime import date as DateType
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.insights import compute_insights
from app.ai.llm import get_llm_client
from app.ai.task_filter_parser import TaskFilterParser
from app.ai.task_parser import TaskParser
from app.ai.week_planner import WeekPlanner
from app.config import settings
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.time import today as today_helper
from app.domains.goals.service import list_goals
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.events_service import list_events_for_task
from app.domains.tasks.schemas import (
    BoardResponse,
    DeferRequest,
    InsightResponse,
    LifeArea,
    ParsedTaskResponse,
    ParseFilterRequest,
    ParseTaskRequest,
    PlanWeekResponse,
    ReorderRequest,
    ScheduleRequest,
    SkipRequest,
    TaskCreate,
    TaskEventResponse,
    TaskFilter,
    TaskResponse,
    TaskUpdate,
)
from app.domains.tasks.service import (
    count_backlog,
    count_board_tasks,
    count_tasks,
    count_tasks_for_week,
    get_task,
    list_backlog,
    list_board_tasks,
    list_completed_tasks_in_range,
    list_completed_tasks_on_day,
    list_tasks,
    list_tasks_for_week,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _task_filter(
    *,
    status: str | None = None,
    priority: int | None = None,
    life_area: LifeArea | None = None,
    goal_id: str | None = None,
    due_after: DateType | None = None,
    due_before: DateType | None = None,
    created_after: DateType | None = None,
    created_before: DateType | None = None,
    scheduled_after: DateType | None = None,
    scheduled_before: DateType | None = None,
    unscheduled: bool | None = None,
    q: str | None = None,
) -> TaskFilter:
    """Assemble the shared predicate from the GET query params."""
    return TaskFilter(
        status=status,
        priority=priority,
        life_area=life_area,
        goal_id=goal_id,
        due_after=due_after,
        due_before=due_before,
        created_after=created_after,
        created_before=created_before,
        scheduled_after=scheduled_after,
        scheduled_before=scheduled_before,
        unscheduled=unscheduled,
        query=q,
    )


@router.get("", response_model=list[TaskResponse])
async def list_tasks_route(
    response: Response,
    status: Annotated[str | None, Query()] = None,
    priority: Annotated[int | None, Query(ge=1, le=5)] = None,
    life_area: Annotated[LifeArea | None, Query()] = None,
    goal_id: Annotated[str | None, Query()] = None,
    due_after: Annotated[DateType | None, Query()] = None,
    due_before: Annotated[DateType | None, Query()] = None,
    created_after: Annotated[DateType | None, Query()] = None,
    created_before: Annotated[DateType | None, Query()] = None,
    scheduled_after: Annotated[DateType | None, Query()] = None,
    scheduled_before: Annotated[DateType | None, Query()] = None,
    unscheduled: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    completed_on: Annotated[DateType | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug("List tasks status=%s priority=%s user=%s", status, priority, current_user.id)
    if completed_on is not None:
        # Single-day completed read for the calendar's day-detail panel:
        # ``GET /api/tasks?completed_on=YYYY-MM-DD``. It replaces the open-task
        # list rather than narrowing it, so the other list params are ignored.
        completed = await list_completed_tasks_on_day(db, current_user.id, completed_on)
        response.headers["X-Total-Count"] = str(len(completed))
        return [TaskResponse.model_validate(t) for t in completed]
    filters = _task_filter(
        status=status,
        priority=priority,
        life_area=life_area,
        goal_id=goal_id,
        due_after=due_after,
        due_before=due_before,
        created_after=created_after,
        created_before=created_before,
        scheduled_after=scheduled_after,
        scheduled_before=scheduled_before,
        unscheduled=unscheduled,
        q=q,
    )
    tasks = await list_tasks(db, current_user.id, filters=filters)
    response.headers["X-Total-Count"] = str(await count_tasks(db, current_user.id, filters=filters))
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/week", response_model=list[TaskResponse])
async def list_week_route(
    response: Response,
    date: DateType = Query(...),
    priority: Annotated[int | None, Query(ge=1, le=5)] = None,
    life_area: Annotated[LifeArea | None, Query()] = None,
    goal_id: Annotated[str | None, Query()] = None,
    due_after: Annotated[DateType | None, Query()] = None,
    due_before: Annotated[DateType | None, Query()] = None,
    created_after: Annotated[DateType | None, Query()] = None,
    created_before: Annotated[DateType | None, Query()] = None,
    scheduled_after: Annotated[DateType | None, Query()] = None,
    scheduled_before: Annotated[DateType | None, Query()] = None,
    unscheduled: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _task_filter(
        priority=priority,
        life_area=life_area,
        goal_id=goal_id,
        due_after=due_after,
        due_before=due_before,
        created_after=created_after,
        created_before=created_before,
        scheduled_after=scheduled_after,
        scheduled_before=scheduled_before,
        unscheduled=unscheduled,
        q=q,
    )
    tasks = await list_tasks_for_week(db, current_user.id, date, filters=filters)
    response.headers["X-Total-Count"] = str(
        await count_tasks_for_week(db, current_user.id, date, filters=filters)
    )
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/backlog", response_model=list[TaskResponse])
async def list_backlog_route(
    response: Response,
    priority: Annotated[int | None, Query(ge=1, le=5)] = None,
    life_area: Annotated[LifeArea | None, Query()] = None,
    goal_id: Annotated[str | None, Query()] = None,
    due_after: Annotated[DateType | None, Query()] = None,
    due_before: Annotated[DateType | None, Query()] = None,
    created_after: Annotated[DateType | None, Query()] = None,
    created_before: Annotated[DateType | None, Query()] = None,
    scheduled_after: Annotated[DateType | None, Query()] = None,
    scheduled_before: Annotated[DateType | None, Query()] = None,
    unscheduled: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _task_filter(
        priority=priority,
        life_area=life_area,
        goal_id=goal_id,
        due_after=due_after,
        due_before=due_before,
        created_after=created_after,
        created_before=created_before,
        scheduled_after=scheduled_after,
        scheduled_before=scheduled_before,
        unscheduled=unscheduled,
        q=q,
    )
    tasks = await list_backlog(db, current_user.id, filters=filters)
    response.headers["X-Total-Count"] = str(
        await count_backlog(db, current_user.id, filters=filters)
    )
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/board", response_model=BoardResponse)
async def list_board_route(
    response: Response,
    priority: Annotated[int | None, Query(ge=1, le=5)] = None,
    life_area: Annotated[LifeArea | None, Query()] = None,
    goal_id: Annotated[str | None, Query()] = None,
    due_after: Annotated[DateType | None, Query()] = None,
    due_before: Annotated[DateType | None, Query()] = None,
    created_after: Annotated[DateType | None, Query()] = None,
    created_before: Annotated[DateType | None, Query()] = None,
    scheduled_after: Annotated[DateType | None, Query()] = None,
    scheduled_before: Annotated[DateType | None, Query()] = None,
    unscheduled: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _task_filter(
        priority=priority,
        life_area=life_area,
        goal_id=goal_id,
        due_after=due_after,
        due_before=due_before,
        created_after=created_after,
        created_before=created_before,
        scheduled_after=scheduled_after,
        scheduled_before=scheduled_before,
        unscheduled=unscheduled,
        q=q,
    )
    buckets = await list_board_tasks(db, current_user.id, filters=filters)
    response.headers["X-Total-Count"] = str(
        await count_board_tasks(db, current_user.id, filters=filters)
    )
    return BoardResponse(
        pending_review=[TaskResponse.model_validate(t) for t in buckets["pending_review"]],
        confirmed=[TaskResponse.model_validate(t) for t in buckets["confirmed"]],
        scheduled=[TaskResponse.model_validate(t) for t in buckets["scheduled"]],
        in_progress=[TaskResponse.model_validate(t) for t in buckets["in_progress"]],
        done=[TaskResponse.model_validate(t) for t in buckets["done"]],
        skipped=[TaskResponse.model_validate(t) for t in buckets["skipped"]],
    )


@router.get("/insights", response_model=list[InsightResponse])
async def insights_route(
    week_start: DateType = Query(..., alias="week_start"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await compute_insights(current_user.id, week_start, db)


@router.get("/completed", response_model=list[TaskResponse])
async def list_completed_route(
    start: Annotated[DateType | None, Query()] = None,
    end: Annotated[DateType | None, Query()] = None,
    completed_on: Annotated[DateType | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Tasks completed on one local day, or across an inclusive local day range.

    Pass ``completed_on=YYYY-MM-DD`` for a single day, or ``start`` and ``end``
    for a range. Each task carries ``goal_name`` for the calendar day detail.
    """
    if completed_on is not None:
        tasks = await list_completed_tasks_on_day(db, current_user.id, completed_on)
    elif start is not None and end is not None:
        tasks = await list_completed_tasks_in_range(db, current_user.id, start=start, end=end)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="provide completed_on, or both start and end",
        )
    return [TaskResponse.model_validate(t) for t in tasks]


@router.post("/parse", response_model=ParsedTaskResponse)
async def parse_task_route(
    req: ParseTaskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    llm = get_llm_client(model=settings.extraction_model)
    parser = TaskParser(llm)
    goals = await list_goals(db, current_user.id)
    goals_context = [
        {
            "id": g.id,
            "name": g.name,
            "description": g.description,
            "why": g.why,
            "life_area": getattr(g, "life_area", None),
        }
        for g in goals
        if g.status == "active"
    ]
    today_d = await today_helper(db, current_user.id)
    result = await parser.parse(req.text, goals=goals_context, today=str(today_d))
    return ParsedTaskResponse.model_validate(result.model_dump())


@router.post("/filter/parse", response_model=TaskFilter)
async def parse_filter_route(
    req: ParseFilterRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Turn a typed sentence into the shared Task Filter (ADR-0024)."""
    llm = get_llm_client(model=settings.extraction_model)
    parser = TaskFilterParser(llm)
    goals = await list_goals(db, current_user.id)
    goals_context = [
        {"id": g.id, "name": g.name, "life_area": g.life_area}
        for g in goals
        if g.status == "active"
    ]
    today_d = await today_helper(db, current_user.id)
    result = await parser.parse(req.text, goals=goals_context, today=today_d)
    await log_llm_call(
        db,
        current_user.id,
        action_type="task_filter_parse",
        input_summary=req.text,
        output_data=result.model_dump(mode="json"),
        model_used=settings.extraction_model,
    )
    await db.commit()
    return result


@router.post("/plan-week", response_model=PlanWeekResponse)
async def plan_week_route(
    date: DateType = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    llm = get_llm_client(model=settings.extraction_model)
    planner = WeekPlanner(llm)

    insights = await compute_insights(current_user.id, date, db)

    backlog_tasks = await list_backlog(db, current_user.id)
    backlog_data = [
        {
            "id": t.id,
            "title": t.title,
            "priority": t.priority,
            "effort_level": t.effort_level,
            "effort_category": t.effort_category,
            "estimated_minutes": t.estimated_minutes,
            "due_date": str(t.due_date) if t.due_date else None,
            "deferred_count": t.deferred_count,
        }
        for t in backlog_tasks
    ]

    week_tasks = await list_tasks_for_week(db, current_user.id, date)
    scheduled_data = [
        {
            "id": t.id,
            "title": t.title,
            "scheduled_date": str(t.scheduled_date),
            "estimated_minutes": t.estimated_minutes,
            "effort_category": t.effort_category,
        }
        for t in week_tasks
    ]

    result = await planner.plan(backlog_data, scheduled_data, str(date), insights)
    return PlanWeekResponse.model_validate(result)


@router.post("", response_model=TaskResponse)
async def create_task_route(
    req: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = req.model_dump(exclude_unset=True)
    data.setdefault("status", "scheduled" if data.get("scheduled_date") else "confirmed")
    try:
        detail = await apply_task_action(
            db, current_user.id, action="create", payload=data, record_audit=False
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    task = await get_task(db, current_user.id, detail["task_id"])
    await db.commit()
    return TaskResponse.model_validate(task)


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskResponse.model_validate(task)


@router.patch("/{task_id}", response_model=TaskResponse)
async def update_task_route(
    task_id: str,
    req: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    try:
        await apply_task_action(
            db,
            current_user.id,
            action="update",
            target_task_id=task_id,
            payload=req.model_dump(exclude_unset=True),
            record_audit=False,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.delete("/{task_id}")
async def delete_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await apply_task_action(
        db, current_user.id, action="delete", target_task_id=task_id, record_audit=False
    )
    await db.commit()
    return {"ok": True}


@router.patch("/{task_id}/schedule", response_model=TaskResponse)
async def schedule_task_route(
    task_id: str,
    req: ScheduleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await apply_task_action(
        db,
        current_user.id,
        action="schedule",
        target_task_id=task_id,
        payload={"schedule_date": req.scheduled_date, "schedule_time": req.scheduled_time},
        record_audit=False,
    )
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.post("/{task_id}/start", response_model=TaskResponse)
async def start_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await apply_task_action(
        db, current_user.id, action="start", target_task_id=task_id, record_audit=False
    )
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.post("/{task_id}/complete", response_model=TaskResponse)
async def complete_task_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    await apply_task_action(
        db, current_user.id, action="complete", target_task_id=task_id, record_audit=False
    )
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.post("/{task_id}/skip", response_model=TaskResponse)
async def skip_task_route(
    task_id: str,
    req: SkipRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    reason = req.reason if req else None
    await apply_task_action(
        db,
        current_user.id,
        action="skip",
        target_task_id=task_id,
        payload={"skip_reason": reason},
        record_audit=False,
    )
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.post("/{task_id}/defer", response_model=TaskResponse)
async def defer_task_route(
    task_id: str,
    req: DeferRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    new_date = req.new_date if req else None
    reason = req.reason if req else None
    await apply_task_action(
        db,
        current_user.id,
        action="defer",
        target_task_id=task_id,
        payload={"defer_until": new_date, "defer_reason": reason},
        record_audit=False,
    )
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)


@router.get("/{task_id}/events", response_model=list[TaskEventResponse])
async def list_task_events_route(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    events = await list_events_for_task(db, task_id)
    return [TaskEventResponse.model_validate(e) for e in events]


@router.post("/{task_id}/reorder", response_model=TaskResponse)
async def reorder_task_route(
    task_id: str,
    req: ReorderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await get_task(db, current_user.id, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    try:
        await apply_task_action(
            db,
            current_user.id,
            action="reorder",
            target_task_id=task_id,
            payload={
                "before_task_id": req.before_task_id,
                "after_task_id": req.after_task_id,
            },
            record_audit=False,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e
    updated = await get_task(db, current_user.id, task_id)
    await db.commit()
    return TaskResponse.model_validate(updated)
