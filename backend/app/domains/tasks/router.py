import logging
from datetime import date as DateType
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, create_model
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.insights import compute_insights
from app.ai.llm import get_llm_client
from app.ai.task_filter_parser import TaskFilterParser
from app.ai.task_parser import TaskParser
from app.ai.task_similarity import find_similar_tasks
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
    ParsedTaskResponse,
    ParseFilterRequest,
    ParseTaskRequest,
    PlanWeekResponse,
    ReorderRequest,
    ScheduleRequest,
    SkipRequest,
    TaskCreate,
    TaskCreateResponse,
    TaskEventResponse,
    TaskFilter,
    TaskResponse,
    TaskSeriesCreatedResponse,
    TaskUpdate,
    WhiteboardRead,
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
from app.domains.tasks.whiteboard import read_whiteboard

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _query_model(
    name: str, *, omit: frozenset[str], extra: dict[str, tuple] | None = None
) -> type[BaseModel]:
    """Derive a FastAPI query model from the one ``TaskFilter`` field list.

    FastAPI binds each field as a query parameter, so a route's surface is
    ``TaskFilter`` minus the fields it does not expose. A new predicate field
    then becomes a query param everywhere it belongs without being restated at
    each route. ``extra`` adds a route-only switch (``completed_on``/``date``);
    those are not predicates, so they are not on ``TaskFilter``.
    """
    fields: dict[str, tuple] = {
        field: (info.annotation, info)
        for field, info in TaskFilter.model_fields.items()
        if field not in omit
    }
    if extra:
        fields.update(extra)
    return create_model(name, **fields)


# ``ids`` is a selection-only predicate (View Component bulk actions pass it),
# never an HTTP query param; ``status`` scopes only the list read. The model must
# be a route's only query param for FastAPI to flatten it, so the route-specific
# switches live on the derived model rather than beside it.
TaskListQuery = _query_model(
    "TaskListQuery",
    omit=frozenset({"ids"}),
    extra={"completed_on": (DateType | None, Field(default=None))},
)
TaskWeekQuery = _query_model(
    "TaskWeekQuery",
    omit=frozenset({"ids", "status"}),
    extra={"date": (DateType, Field(...))},
)
TaskNarrowingQuery = _query_model("TaskNarrowingQuery", omit=frozenset({"ids", "status"}))


def _as_task_filter(query: BaseModel) -> TaskFilter:
    """Widen an HTTP query model to the canonical predicate the service reads.

    The query models carry only the fields a route exposes; the service works in
    the one ``TaskFilter``, so the omitted fields take their defaults here.
    """
    return TaskFilter(**query.model_dump(include=set(TaskFilter.model_fields)))


@router.get("", response_model=list[TaskResponse])
async def list_tasks_route(
    response: Response,
    params: Annotated[TaskListQuery, Query()],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug(
        "List tasks status=%s priority=%s user=%s",
        params.status,
        params.priority,
        current_user.id,
    )
    if params.completed_on is not None:
        # Single-day completed read for the calendar's day-detail panel:
        # ``GET /api/tasks?completed_on=YYYY-MM-DD``. It replaces the open-task
        # list rather than narrowing it, so the other list params are ignored.
        completed = await list_completed_tasks_on_day(db, current_user.id, params.completed_on)
        response.headers["X-Total-Count"] = str(len(completed))
        return [TaskResponse.model_validate(t) for t in completed]
    filters = _as_task_filter(params)
    tasks = await list_tasks(db, current_user.id, filters=filters)
    response.headers["X-Total-Count"] = str(await count_tasks(db, current_user.id, filters=filters))
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/week", response_model=list[TaskResponse])
async def list_week_route(
    response: Response,
    params: Annotated[TaskWeekQuery, Query()],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _as_task_filter(params)
    tasks = await list_tasks_for_week(db, current_user.id, params.date, filters=filters)
    response.headers["X-Total-Count"] = str(
        await count_tasks_for_week(db, current_user.id, params.date, filters=filters)
    )
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/backlog", response_model=list[TaskResponse])
async def list_backlog_route(
    response: Response,
    params: Annotated[TaskNarrowingQuery, Query()],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _as_task_filter(params)
    tasks = await list_backlog(db, current_user.id, filters=filters)
    response.headers["X-Total-Count"] = str(
        await count_backlog(db, current_user.id, filters=filters)
    )
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/board", response_model=BoardResponse)
async def list_board_route(
    response: Response,
    params: Annotated[TaskNarrowingQuery, Query()],
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = _as_task_filter(params)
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


@router.get("/whiteboard", response_model=WhiteboardRead)
async def whiteboard_route(
    date: Annotated[DateType | None, Query()] = None,
    order: Annotated[Literal["coach", "mine"] | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The one board read: four zones, counts, carried days and drawer order.

    A named read (like ``service.plannable_tasks``): no writes, no signal state,
    no LLM. ``date`` defaults to the user-local today through the Clock; an
    explicit date is still interpreted as that user-local day.
    """
    return await read_whiteboard(db, current_user.id, day=date, order=order)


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


@router.post("", response_model=TaskCreateResponse)
async def create_task_route(
    req: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a task; a ``repeat`` payload creates an internal series anchor.

    A one-off create (no ``repeat``) always returns the ordinary ``TaskResponse``,
    so existing clients are untouched. A repeating create returns today's
    ordinary task when the rule matches today, and the documented
    ``TaskSeriesCreatedResponse`` when the first occurrence is in the future —
    the spec forbids inventing a future row.
    """
    data = req.model_dump(exclude_unset=True)
    data.pop("confirm_similar", None)
    # Show, don't silently duplicate: an existing task with the same intent ends
    # the create with a 409 carrying the matches. The client re-sends with
    # ``confirm_similar: true`` once the user chooses to create another.
    if not req.confirm_similar:
        similar = await find_similar_tasks(
            db,
            current_user.id,
            title=req.title,
            description=req.description,
        )
        if similar:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "similar_tasks",
                    "message": "This looks like a task you already have.",
                    "tasks": [task.model_dump(mode="json") for task in similar],
                },
            )
    try:
        detail = await apply_task_action(
            db, current_user.id, action="create", payload=data, record_audit=False
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    if "task_id" not in detail:
        await db.commit()
        return TaskSeriesCreatedResponse(
            series_id=detail["series_id"],
            repeat=detail["repeat"],
            repeat_label=detail["repeat_label"],
            first_occurrence_date=detail["first_occurrence_date"],
        )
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
    try:
        await apply_task_action(
            db,
            current_user.id,
            action="schedule",
            target_task_id=task_id,
            payload={"schedule_date": req.scheduled_date, "schedule_time": req.scheduled_time},
            record_audit=False,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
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
    try:
        await apply_task_action(
            db,
            current_user.id,
            action="defer",
            target_task_id=task_id,
            payload={"defer_until": new_date, "defer_reason": reason},
            record_audit=False,
        )
    except ValueError as e:
        # Deferring an occurrence onto a date its series already occupies is a
        # validation error (the unique index would otherwise raise): report it
        # as 422 so the UI can point at the collision instead of dropping it.
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)) from e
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
