# Task Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Full task lifecycle with AI enrichment — capture from journal/UI, week planning, backlog management, and goal integration.

**Architecture:** Extends existing task domain (models/service/router/schemas) with new columns, a `task_events` audit table, three new AI services (task parser, goal decomposer, week arranger), and a new `/tasks` frontend page with week view, backlog rail, and task detail modal. Goal model gets `inactive` status. Weekly summary generation piggybacks goal decomposition.

**Tech Stack:** Python/FastAPI, SQLAlchemy, Alembic, LiteLLM, React/TypeScript, Tailwind CSS v4

**Spec:** `docs/superpowers/specs/2026-05-02-task-manager-design.md`

---

## File Structure

### Backend — new files

| File | Responsibility |
|------|---------------|
| `alembic/versions/XXXX_task_manager_phase3.py` | Migration: new columns on tasks, new task_events table |
| `app/domains/tasks/events_models.py` | TaskEvent SQLAlchemy model |
| `app/domains/tasks/events_service.py` | log_event, list_events_for_task, get_deferral_stats |
| `app/ai/task_parser.py` | Natural language → parsed task preview |
| `app/ai/goal_decomposer.py` | Active goals → task suggestions |
| `app/ai/week_arranger.py` | Backlog → proposed week arrangement |
| `backend/tests/domains/test_task_lifecycle.py` | Task lifecycle + events tests |
| `backend/tests/test_task_parser.py` | NL parsing tests |
| `backend/tests/test_goal_decomposer.py` | Goal decomposition tests |
| `backend/tests/test_week_arranger.py` | Week arrangement tests |

### Backend — modified files

| File | Changes |
|------|---------|
| `app/domains/tasks/models.py` | Add 7 new columns |
| `app/domains/tasks/schemas.py` | Add new fields to create/update/response, add week/backlog/parse schemas |
| `app/domains/tasks/service.py` | Add schedule/complete/skip/defer/start + week/backlog queries |
| `app/domains/tasks/router.py` | Add 10 new endpoints |
| `app/domains/goals/models.py` | No schema change (status is free string), but document `inactive` |
| `app/domains/goals/router.py` | Add PATCH /goals/{id}/status endpoint |
| `app/domains/goals/service.py` | Add update_goal_status function |
| `app/domains/goals/schemas.py` | Add GoalStatusUpdate schema |
| `app/ai/schemas.py` | Add new fields to ExtractedTask |
| `app/ai/prompts.py` | Update extraction prompt for effort/estimate fields |
| `app/domains/suggestions/service.py` | Update _materialize_task for new fields |
| `app/domains/weekly_summaries/router.py` | Piggyback goal decomposition on generate |
| `app/widgets/router.py` | Add task_backlog_peek and task_patterns widget routes |
| `app/main.py` | No changes needed (task router already registered) |
| `backend/tests/conftest.py` | Add task_events model import |

### Frontend — new files

| File | Responsibility |
|------|---------------|
| `src/api/tasks.ts` | Task API client |
| `src/pages/Tasks.tsx` | Tasks page — week view + header |
| `src/components/WeekStrip.tsx` | Mon–Sun day tabs with density dots |
| `src/components/DaySection.tsx` | Day header + task cards for one day |
| `src/components/TaskCard.tsx` | Single task card with checkbox, chips, meta |
| `src/components/GhostTaskCard.tsx` | AI-suggested card (from arrange-week) |
| `src/components/TaskDetailModal.tsx` | Task detail modal — edit fields, status transitions, history |
| `src/components/BacklogPanel.tsx` | Expanded backlog view for companion rail |
| `src/components/InlineTaskInput.tsx` | Natural language task creation input |
| `src/hooks/useWeekTasks.ts` | Fetch + cache week tasks |
| `src/hooks/useBacklog.ts` | Fetch + cache backlog |

### Frontend — modified files

| File | Changes |
|------|---------|
| `src/types/api.ts` | Add Task, TaskCreate, TaskParsed, WeekArrangement, PageId update |
| `src/App.tsx` | Add /tasks route |
| `src/components/TopNav.tsx` | Add Plan verb with Tasks destination |
| `src/components/CompanionRail.tsx` | Add tasks page mapping, resizable rail, backlog expand/collapse |
| `src/components/RailWidget.tsx` | Add task_backlog_peek and task_patterns widget renderers |
| `src/pages/Goals.tsx` | Add active/inactive sections, status toggle |

---

## Task 1: Database Migration — New Task Columns + TaskEvent Table

**Files:**
- Create: `alembic/versions/XXXX_task_manager_phase3.py`
- Modify: `app/domains/tasks/models.py`
- Create: `app/domains/tasks/events_models.py`
- Modify: `backend/tests/conftest.py`

- [x] **Step 1: Add new columns to Task model**

In `app/domains/tasks/models.py`, add after the existing `updated_at` field:

```python
import uuid
from datetime import date, datetime, time

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, Time, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ai_reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effort_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deferred_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [x] **Step 2: Create TaskEvent model**

Create `app/domains/tasks/events_models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.core.models import Base


class TaskEvent(Base):
    __tablename__ = "task_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    from_status: Mapped[str] = mapped_column(String(50), nullable=False)
    to_status: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

- [x] **Step 3: Add model import to conftest.py**

In `backend/tests/conftest.py`, add after the existing task models import:

```python
import app.domains.tasks.events_models  # noqa: F401
```

- [x] **Step 4: Generate Alembic migration**

Run: `cd backend && alembic revision --autogenerate -m "task manager phase3: new columns and task_events table"`

Expected: New migration file created in `alembic/versions/`

- [x] **Step 5: Run migration**

Run: `cd backend && alembic upgrade head`

Expected: Migration applied successfully

- [x] **Step 6: Run existing tests to verify no breakage**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All existing tests pass

- [x] **Step 7: Commit**

```bash
git add backend/app/domains/tasks/models.py backend/app/domains/tasks/events_models.py backend/alembic/versions/ backend/tests/conftest.py
git commit -m "feat: add task manager columns and task_events table"
```

---

## Task 2: Task Events Service

**Files:**
- Create: `app/domains/tasks/events_service.py`
- Create: `backend/tests/domains/test_task_events.py`

- [x] **Step 1: Write failing tests for task events**

Create `backend/tests/domains/test_task_events.py`:

```python
import pytest

from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.events_service import get_deferral_stats, list_events_for_task, log_event
from app.domains.tasks.models import Task


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "events@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_task(auth_and_user, db):
    _, user_id = auth_and_user
    task = Task(user_id=user_id, title="Test task", status="confirmed")
    db.add(task)
    await db.flush()
    return task


async def test_log_event_creates_record(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    event = await log_event(
        db, seed_task.id, user_id, "confirmed", "scheduled", reason=None, metadata=None
    )
    assert event.task_id == seed_task.id
    assert event.from_status == "confirmed"
    assert event.to_status == "scheduled"


async def test_log_event_with_reason_and_metadata(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    event = await log_event(
        db,
        seed_task.id,
        user_id,
        "scheduled",
        "confirmed",
        reason="Too busy today",
        metadata={"original_date": "2026-05-06"},
    )
    assert event.reason == "Too busy today"
    assert event.metadata_json == {"original_date": "2026-05-06"}


async def test_list_events_for_task(db, auth_and_user, seed_task):
    _, user_id = auth_and_user
    await log_event(db, seed_task.id, user_id, "confirmed", "scheduled")
    await log_event(db, seed_task.id, user_id, "scheduled", "in_progress")
    events = await list_events_for_task(db, seed_task.id)
    assert len(events) == 2
    assert events[0].to_status == "scheduled"
    assert events[1].to_status == "in_progress"


async def test_get_deferral_stats(db, auth_and_user):
    _, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="Task A", status="confirmed", deferred_count=3)
    t2 = Task(user_id=user_id, title="Task B", status="confirmed", deferred_count=1)
    t3 = Task(user_id=user_id, title="Task C", status="done", deferred_count=0)
    db.add_all([t1, t2, t3])
    await db.flush()
    for i in range(3):
        await log_event(db, t1.id, user_id, "scheduled", "confirmed", reason=f"Reason {i}")
    await log_event(db, t2.id, user_id, "scheduled", "confirmed", reason="Busy")

    stats = await get_deferral_stats(db, user_id)
    assert stats["total_deferrals"] == 4
    assert stats["most_deferred_task"]["title"] == "Task A"
    assert stats["most_deferred_task"]["count"] == 3
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_task_events.py -v`

Expected: FAIL — `events_service` module not found

- [x] **Step 3: Implement task events service**

Create `app/domains/tasks/events_service.py`:

```python
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def log_event(
    db: AsyncSession,
    task_id: str,
    user_id: str,
    from_status: str,
    to_status: str,
    reason: str | None = None,
    metadata: dict | None = None,
) -> TaskEvent:
    event = TaskEvent(
        task_id=task_id,
        user_id=user_id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
        metadata_json=metadata,
    )
    db.add(event)
    await db.flush()
    logger.info("Task event logged task=%s %s→%s user=%s", task_id, from_status, to_status, user_id)
    await db.refresh(event)
    return event


async def list_events_for_task(db: AsyncSession, task_id: str) -> list[TaskEvent]:
    result = await db.execute(
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id)
        .order_by(TaskEvent.created_at.asc())
    )
    return list(result.scalars().all())


async def get_deferral_stats(db: AsyncSession, user_id: str) -> dict:
    result = await db.execute(
        select(Task)
        .where(Task.user_id == user_id, Task.deferred_count > 0)
        .order_by(Task.deferred_count.desc())
    )
    deferred_tasks = list(result.scalars().all())
    total = sum(t.deferred_count for t in deferred_tasks)
    most_deferred = deferred_tasks[0] if deferred_tasks else None
    return {
        "total_deferrals": total,
        "tasks_deferred": len(deferred_tasks),
        "most_deferred_task": {
            "id": most_deferred.id,
            "title": most_deferred.title,
            "count": most_deferred.deferred_count,
        }
        if most_deferred
        else None,
    }
```

- [x] **Step 4: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/domains/test_task_events.py -v`

Expected: All 4 tests PASS

- [x] **Step 5: Commit**

```bash
git add backend/app/domains/tasks/events_service.py backend/tests/domains/test_task_events.py
git commit -m "feat: add task events service for status transition audit trail"
```

---

## Task 3: Task Lifecycle Service Extensions

**Files:**
- Modify: `app/domains/tasks/service.py`
- Modify: `app/domains/tasks/schemas.py`
- Create: `backend/tests/domains/test_task_lifecycle.py`

- [x] **Step 1: Write failing tests for task lifecycle**

Create `backend/tests/domains/test_task_lifecycle.py`:

```python
from datetime import date, datetime

import pytest

from app.domains.tasks.models import Task


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "lifecycle@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def seed_backlog_task(auth_and_user, db):
    _, user_id = auth_and_user
    task = Task(
        user_id=user_id,
        title="Backlog task",
        status="confirmed",
        priority=3,
        estimated_minutes=30,
        effort_level="medium",
        effort_category="admin",
    )
    db.add(task)
    await db.flush()
    return task


async def test_schedule_task(client, auth_and_user, seed_backlog_task):
    headers, _ = auth_and_user
    res = await client.patch(
        f"/api/tasks/{seed_backlog_task.id}/schedule",
        headers=headers,
        json={"scheduled_date": "2026-05-06", "scheduled_time": "14:00"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["scheduled_date"] == "2026-05-06"
    assert res.json()["scheduled_time"] == "14:00:00"


async def test_start_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="Scheduled task", status="scheduled", scheduled_date=date(2026, 5, 6))
    db.add(task)
    await db.flush()

    res = await client.post(f"/api/tasks/{task.id}/start", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "in_progress"


async def test_complete_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="In progress task", status="in_progress")
    db.add(task)
    await db.flush()

    res = await client.post(f"/api/tasks/{task.id}/complete", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "done"
    assert res.json()["completed_at"] is not None


async def test_skip_task(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="Skip me", status="scheduled")
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/skip", headers=headers, json={"reason": "Not relevant anymore"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "skipped"


async def test_defer_task_with_new_date(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id, title="Defer me", status="scheduled", scheduled_date=date(2026, 5, 6)
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer",
        headers=headers,
        json={"new_date": "2026-05-08", "reason": "Too busy today"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["scheduled_date"] == "2026-05-08"
    assert res.json()["deferred_count"] == 1


async def test_defer_task_without_date_goes_to_backlog(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id, title="Defer to backlog", status="scheduled", scheduled_date=date(2026, 5, 6)
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer", headers=headers, json={"reason": "Maybe next week"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed"
    assert res.json()["scheduled_date"] is None
    assert res.json()["deferred_count"] == 1


async def test_defer_increments_count(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(
        user_id=user_id, title="Defer twice", status="scheduled",
        scheduled_date=date(2026, 5, 6), deferred_count=2,
    )
    db.add(task)
    await db.flush()

    res = await client.post(
        f"/api/tasks/{task.id}/defer", headers=headers, json={"reason": "Again"}
    )
    assert res.json()["deferred_count"] == 3


async def test_list_week_tasks(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="Monday task", status="scheduled", scheduled_date=date(2026, 5, 4))
    t2 = Task(user_id=user_id, title="Wednesday task", status="scheduled", scheduled_date=date(2026, 5, 6))
    t3 = Task(user_id=user_id, title="Next week task", status="scheduled", scheduled_date=date(2026, 5, 12))
    db.add_all([t1, t2, t3])
    await db.flush()

    res = await client.get("/api/tasks/week?date=2026-05-04", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 2
    titles = [t["title"] for t in data]
    assert "Monday task" in titles
    assert "Wednesday task" in titles
    assert "Next week task" not in titles


async def test_list_backlog(client, auth_and_user, db):
    headers, user_id = auth_and_user
    t1 = Task(user_id=user_id, title="Backlog item", status="confirmed")
    t2 = Task(user_id=user_id, title="Overdue", status="scheduled", scheduled_date=date(2020, 1, 1))
    t3 = Task(user_id=user_id, title="Scheduled future", status="scheduled", scheduled_date=date(2030, 1, 1))
    t4 = Task(user_id=user_id, title="Done task", status="done")
    db.add_all([t1, t2, t3, t4])
    await db.flush()

    res = await client.get("/api/tasks/backlog", headers=headers)
    assert res.status_code == 200
    titles = [t["title"] for t in res.json()]
    assert "Backlog item" in titles
    assert "Overdue" in titles
    assert "Scheduled future" not in titles
    assert "Done task" not in titles


async def test_task_events_logged_on_complete(client, auth_and_user, db):
    headers, user_id = auth_and_user
    task = Task(user_id=user_id, title="Complete me", status="in_progress")
    db.add(task)
    await db.flush()

    await client.post(f"/api/tasks/{task.id}/complete", headers=headers)
    events_res = await client.get(f"/api/tasks/{task.id}/events", headers=headers)
    assert events_res.status_code == 200
    events = events_res.json()
    assert len(events) == 1
    assert events[0]["from_status"] == "in_progress"
    assert events[0]["to_status"] == "done"
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_task_lifecycle.py -v`

Expected: FAIL — new endpoints and service functions don't exist yet

- [x] **Step 3: Update task schemas**

Replace `app/domains/tasks/schemas.py`:

```python
from datetime import date, datetime, time

from pydantic import BaseModel, Field


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: date | None = None
    goal_id: str | None = None
    source_id: str | None = None
    ai_reasoning: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: int | None = None
    status: str | None = None
    due_date: date | None = None
    goal_id: str | None = None
    source_id: str | None = None
    ai_reasoning: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None


class TaskResponse(BaseModel):
    id: str
    user_id: str
    title: str
    description: str | None
    priority: int
    status: str
    due_date: date | None
    goal_id: str | None
    source_id: str | None
    ai_reasoning: str | None
    estimated_minutes: int | None
    effort_level: str | None
    effort_category: str | None
    scheduled_date: date | None
    scheduled_time: time | None
    completed_at: datetime | None
    deferred_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ScheduleRequest(BaseModel):
    scheduled_date: date
    scheduled_time: time | None = None


class DeferRequest(BaseModel):
    new_date: date | None = None
    reason: str | None = None


class SkipRequest(BaseModel):
    reason: str | None = None


class TaskEventResponse(BaseModel):
    id: str
    task_id: str
    from_status: str
    to_status: str
    reason: str | None
    metadata: dict | None = Field(None, validation_alias="metadata_json")
    created_at: datetime

    model_config = {"from_attributes": True}


class ParseTaskRequest(BaseModel):
    text: str


class ParsedTaskResponse(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: date | None = None
    scheduled_date: date | None = None
    scheduled_time: time | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    goal_id: str | None = None
    ai_reasoning: str | None = None


class ArrangeWeekResponse(BaseModel):
    arrangements: list[dict]
```

- [x] **Step 4: Extend task service**

Replace `app/domains/tasks/service.py`:

```python
import logging
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.events_service import log_event
from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def list_tasks(
    db: AsyncSession, user_id: str, status: str | None = None, priority: int | None = None
) -> list[Task]:
    query = select(Task).where(Task.user_id == user_id)
    if status is not None:
        query = query.where(Task.status == status)
    if priority is not None:
        query = query.where(Task.priority == priority)
    result = await db.execute(query)
    tasks = list(result.scalars().all())
    logger.debug("Listed tasks user=%s status=%s count=%d", user_id, status, len(tasks))
    return tasks


async def get_task(db: AsyncSession, user_id: str, task_id: str) -> Task | None:
    result = await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    return result.scalar_one_or_none()


async def create_task(db: AsyncSession, user_id: str, data: dict) -> Task:
    task = Task(user_id=user_id, **data)
    db.add(task)
    await db.flush()
    logger.info("Task created id=%s user=%s", task.id, user_id)
    await db.refresh(task)
    return task


async def update_task(db: AsyncSession, task: Task, data: dict) -> Task:
    for key, value in data.items():
        setattr(task, key, value)
    await db.flush()
    await db.refresh(task)
    logger.info("Task updated id=%s user=%s", task.id, task.user_id)
    return task


async def delete_task(db: AsyncSession, task: Task) -> None:
    logger.info("Task deleted id=%s user=%s", task.id, task.user_id)
    await db.delete(task)
    await db.flush()


async def schedule_task(
    db: AsyncSession, task: Task, scheduled_date: date, scheduled_time: time | None = None
) -> Task:
    old_status = task.status
    task.scheduled_date = scheduled_date
    task.scheduled_time = scheduled_time
    task.status = "scheduled"
    await db.flush()
    await log_event(db, task.id, task.user_id, old_status, "scheduled")
    await db.refresh(task)
    logger.info("Task scheduled id=%s date=%s user=%s", task.id, scheduled_date, task.user_id)
    return task


async def start_task(db: AsyncSession, task: Task) -> Task:
    old_status = task.status
    task.status = "in_progress"
    await db.flush()
    await log_event(db, task.id, task.user_id, old_status, "in_progress")
    await db.refresh(task)
    logger.info("Task started id=%s user=%s", task.id, task.user_id)
    return task


async def complete_task(db: AsyncSession, task: Task) -> Task:
    old_status = task.status
    task.status = "done"
    task.completed_at = datetime.now(UTC)
    await db.flush()
    await log_event(db, task.id, task.user_id, old_status, "done")
    await db.refresh(task)
    logger.info("Task completed id=%s user=%s", task.id, task.user_id)
    return task


async def skip_task(db: AsyncSession, task: Task, reason: str | None = None) -> Task:
    old_status = task.status
    task.status = "skipped"
    await db.flush()
    await log_event(db, task.id, task.user_id, old_status, "skipped", reason=reason)
    await db.refresh(task)
    logger.info("Task skipped id=%s user=%s", task.id, task.user_id)
    return task


async def defer_task(
    db: AsyncSession, task: Task, new_date: date | None = None, reason: str | None = None
) -> Task:
    old_status = task.status
    original_date = str(task.scheduled_date) if task.scheduled_date else None
    task.deferred_count += 1
    if new_date:
        task.scheduled_date = new_date
        task.status = "scheduled"
    else:
        task.scheduled_date = None
        task.scheduled_time = None
        task.status = "confirmed"
    await db.flush()
    await log_event(
        db,
        task.id,
        task.user_id,
        old_status,
        task.status,
        reason=reason,
        metadata={"original_date": original_date} if original_date else None,
    )
    await db.refresh(task)
    logger.info("Task deferred id=%s count=%d user=%s", task.id, task.deferred_count, task.user_id)
    return task


async def list_tasks_for_week(db: AsyncSession, user_id: str, week_start: date) -> list[Task]:
    week_end = week_start + timedelta(days=7)
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
        )
        .order_by(Task.scheduled_date, Task.priority)
    )
    tasks = list(result.scalars().all())
    logger.debug("Listed week tasks user=%s start=%s count=%d", user_id, week_start, len(tasks))
    return tasks


async def list_backlog(db: AsyncSession, user_id: str) -> list[Task]:
    today = date.today()
    result = await db.execute(
        select(Task)
        .where(
            Task.user_id == user_id,
            (
                (Task.status == "confirmed")
                | ((Task.status == "scheduled") & (Task.scheduled_date < today))
            ),
        )
        .order_by(Task.priority, Task.created_at)
    )
    tasks = list(result.scalars().all())
    logger.debug("Listed backlog user=%s count=%d", user_id, len(tasks))
    return tasks
```

- [x] **Step 5: Extend task router with new endpoints**

Replace `app/domains/tasks/router.py`:

```python
import logging
from datetime import date as DateType
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.tasks.events_service import list_events_for_task
from app.domains.tasks.schemas import (
    DeferRequest,
    ScheduleRequest,
    SkipRequest,
    TaskCreate,
    TaskEventResponse,
    TaskResponse,
    TaskUpdate,
)
from app.domains.tasks.service import (
    complete_task,
    create_task,
    defer_task,
    delete_task,
    get_task,
    list_backlog,
    list_tasks,
    list_tasks_for_week,
    schedule_task,
    skip_task,
    start_task,
    update_task,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskResponse])
async def list_tasks_route(
    status: Annotated[str | None, Query()] = None,
    priority: Annotated[int | None, Query()] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    logger.debug("List tasks status=%s priority=%s user=%s", status, priority, current_user.id)
    tasks = await list_tasks(db, current_user.id, status=status, priority=priority)
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/week", response_model=list[TaskResponse])
async def list_week_route(
    date: DateType = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tasks = await list_tasks_for_week(db, current_user.id, date)
    return [TaskResponse.model_validate(t) for t in tasks]


@router.get("/backlog", response_model=list[TaskResponse])
async def list_backlog_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tasks = await list_backlog(db, current_user.id)
    return [TaskResponse.model_validate(t) for t in tasks]


@router.post("", response_model=TaskResponse)
async def create_task_route(
    req: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await create_task(db, current_user.id, req.model_dump(exclude_unset=True))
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
    updated = await update_task(db, task, req.model_dump(exclude_unset=True))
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
    await delete_task(db, task)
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
    updated = await schedule_task(db, task, req.scheduled_date, req.scheduled_time)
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
    updated = await start_task(db, task)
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
    updated = await complete_task(db, task)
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
    updated = await skip_task(db, task, reason=reason)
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
    updated = await defer_task(db, task, new_date=new_date, reason=reason)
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
```

- [x] **Step 6: Run all tests**

Run: `cd backend && python -m pytest tests/domains/test_task_lifecycle.py tests/domains/test_task_events.py -v`

Expected: All tests PASS

- [x] **Step 7: Run full test suite for regressions**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All existing tests still pass

- [x] **Step 8: Commit**

```bash
git add backend/app/domains/tasks/
git commit -m "feat: add task lifecycle endpoints — schedule, complete, skip, defer, week, backlog"
```

---

## Task 4: Goal Status (Active/Inactive) Endpoint

**Files:**
- Modify: `app/domains/goals/schemas.py`
- Modify: `app/domains/goals/service.py`
- Modify: `app/domains/goals/router.py`
- Create: `backend/tests/domains/test_goal_status.py`

- [x] **Step 1: Write failing tests**

Create `backend/tests/domains/test_goal_status.py`:

```python
import pytest


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "goalstatus@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_set_goal_inactive(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Learn music", "category": "personal"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "inactive"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "inactive"


async def test_reactivate_goal(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Learn driving", "category": "personal"}
    )
    goal_id = goal.json()["id"]

    await client.patch(f"/api/goals/{goal_id}/status", headers=headers, json={"status": "inactive"})
    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "active"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "active"


async def test_complete_goal(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Ship MVP", "category": "projects"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "completed"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert res.json()["finished_at"] is not None


async def test_invalid_status_rejected(client, auth_and_user):
    headers, _ = auth_and_user
    goal = await client.post(
        "/api/goals", headers=headers, json={"name": "Test", "category": "test"}
    )
    goal_id = goal.json()["id"]

    res = await client.patch(
        f"/api/goals/{goal_id}/status", headers=headers, json={"status": "invalid"}
    )
    assert res.status_code == 422


async def test_list_goals_includes_inactive(client, auth_and_user):
    headers, _ = auth_and_user
    await client.post("/api/goals", headers=headers, json={"name": "Active goal", "category": "a"})
    g2 = await client.post(
        "/api/goals", headers=headers, json={"name": "Inactive goal", "category": "b"}
    )
    await client.patch(
        f"/api/goals/{g2.json()['id']}/status", headers=headers, json={"status": "inactive"}
    )

    res = await client.get("/api/goals", headers=headers)
    assert len(res.json()) == 2
    statuses = {g["status"] for g in res.json()}
    assert "active" in statuses
    assert "inactive" in statuses
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_goal_status.py -v`

Expected: FAIL — `/api/goals/{id}/status` endpoint doesn't exist

- [x] **Step 3: Add GoalStatusUpdate schema**

In `app/domains/goals/schemas.py`, add:

```python
from typing import Literal

class GoalStatusUpdate(BaseModel):
    status: Literal["active", "inactive", "completed"]
```

- [x] **Step 4: Add update_goal_status to service**

In `app/domains/goals/service.py`, add:

```python
from datetime import UTC, datetime


async def update_goal_status(db: AsyncSession, goal: Goal, new_status: str) -> Goal:
    goal.status = new_status
    if new_status == "completed":
        goal.finished_at = datetime.now(UTC)
    elif goal.finished_at and new_status != "completed":
        goal.finished_at = None
    await db.flush()
    await db.refresh(goal)
    logger.info("Goal status updated id=%s status=%s user=%s", goal.id, new_status, goal.user_id)
    return goal
```

- [x] **Step 5: Add status endpoint to goals router**

In `app/domains/goals/router.py`, add:

```python
from app.domains.goals.schemas import GoalStatusUpdate
from app.domains.goals.service import update_goal_status


@router.patch("/{goal_id}/status", response_model=GoalResponse)
async def update_goal_status_route(
    goal_id: str,
    req: GoalStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    updated = await update_goal_status(db, goal, req.status)
    return GoalResponse.model_validate(updated)
```

- [x] **Step 6: Run tests**

Run: `cd backend && python -m pytest tests/domains/test_goal_status.py -v`

Expected: All 5 tests PASS

- [x] **Step 7: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 8: Commit**

```bash
git add backend/app/domains/goals/ backend/tests/domains/test_goal_status.py
git commit -m "feat: add goal active/inactive/completed status endpoint"
```

---

## Task 5: AI Task Parser (Natural Language → Parsed Task)

**Files:**
- Create: `app/ai/task_parser.py`
- Create: `backend/tests/test_task_parser.py`

- [x] **Step 1: Write failing tests**

Create `backend/tests/test_task_parser.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.task_parser import TaskParser


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_parse_simple_task():
    parsed = {
        "title": "Call amma",
        "priority": 3,
        "due_date": "2026-05-07",
        "scheduled_date": "2026-05-07",
        "scheduled_time": "18:00",
        "estimated_minutes": 15,
        "effort_level": "light",
        "effort_category": "social",
        "goal_id": None,
        "ai_reasoning": "Parsed 'tomorrow evening' as May 7 18:00, duration from '~15min'",
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(parsed))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("call amma tomorrow evening ~15min", goals=[])

    assert result.title == "Call amma"
    assert result.estimated_minutes == 15
    assert result.effort_level == "light"
    assert result.effort_category == "social"


async def test_parse_with_goal_matching():
    goals = [{"id": "goal-1", "name": "Learn music", "description": "Start learning Carnatic vocals"}]
    parsed = {
        "title": "Research Carnatic vocal teachers",
        "priority": 3,
        "due_date": None,
        "scheduled_date": None,
        "scheduled_time": None,
        "estimated_minutes": 60,
        "effort_level": "medium",
        "effort_category": "deep_work",
        "goal_id": "goal-1",
        "ai_reasoning": "Matches 'Learn music' goal — research step",
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(parsed))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        parser = TaskParser(llm)
        result = await parser.parse("research carnatic vocal teachers near bangalore", goals=goals)

    assert result.goal_id == "goal-1"
    assert result.effort_category == "deep_work"
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_task_parser.py -v`

Expected: FAIL — `task_parser` module not found

- [x] **Step 3: Implement task parser**

Create `app/ai/task_parser.py`:

```python
import json
import logging

from app.ai.llm import LiteLLMClient
from app.ai.schemas import ParsedTask

logger = logging.getLogger(__name__)

TASK_PARSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Parse the user's natural language input into a structured task.\n\n"
    "Return JSON with:\n"
    "- title: clean task title (imperative form)\n"
    "- priority: 1-5 (1=urgent, 5=someday). Default 3.\n"
    "- due_date: YYYY-MM-DD or null\n"
    "- scheduled_date: YYYY-MM-DD or null (when to do it)\n"
    "- scheduled_time: HH:MM or null\n"
    "- estimated_minutes: integer or null. Infer from context: "
    "'call' → 15, 'research' → 60, 'draft' → 45, 'meeting' → 30, 'buy' → 30. "
    "If user specifies (e.g. '~2hr'), use that.\n"
    "- effort_level: 'light', 'medium', or 'heavy'\n"
    "- effort_category: one of 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'\n"
    "- goal_id: if the task clearly relates to a user goal, include the goal id. Otherwise null.\n"
    "- ai_reasoning: brief explanation of how you parsed the input\n\n"
    "Today's date context will be provided. Use it for relative dates ('tomorrow', 'next week')."
)


class TaskParser:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def parse(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: str | None = None,
    ) -> ParsedTask:
        goals_block = json.dumps(goals, indent=2) if goals else "No active goals."
        today_str = today or "not specified"

        user_msg = (
            f"Today's date: {today_str}\n"
            f"User's active goals:\n{goals_block}\n\n"
            f"Task input: {text}"
        )
        logger.info("Parsing task text_len=%d", len(text))
        result = await self.llm.complete(user_msg, response_model=ParsedTask, system_prompt=TASK_PARSE_SYSTEM)
        logger.info("Task parsed title=%s", result.title)
        return result
```

- [x] **Step 4: Add ParsedTask to ai/schemas.py**

In `app/ai/schemas.py`, add:

```python
class ParsedTask(BaseModel):
    title: str
    priority: int = 3
    due_date: str | None = None
    scheduled_date: str | None = None
    scheduled_time: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    goal_id: str | None = None
    ai_reasoning: str | None = None
```

- [x] **Step 5: Run tests**

Run: `cd backend && python -m pytest tests/test_task_parser.py -v`

Expected: All 2 tests PASS

- [x] **Step 6: Add parse endpoint to task router**

In `app/domains/tasks/router.py`, add after the imports:

```python
from app.ai.llm import LiteLLMClient
from app.ai.task_parser import TaskParser
from app.config import settings
from app.domains.goals.service import list_goals
from app.domains.tasks.schemas import ParsedTaskResponse, ParseTaskRequest
```

Add the route (before the `/{task_id}` routes to avoid path conflicts):

```python
@router.post("/parse", response_model=ParsedTaskResponse)
async def parse_task_route(
    req: ParseTaskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    parser = TaskParser(llm)
    goals = await list_goals(db, current_user.id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description}
        for g in goals
        if g.status == "active"
    ]
    from datetime import date
    result = await parser.parse(req.text, goals=goals_context, today=str(date.today()))
    return ParsedTaskResponse.model_validate(result.model_dump())
```

- [x] **Step 7: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 8: Commit**

```bash
git add backend/app/ai/task_parser.py backend/app/ai/schemas.py backend/app/domains/tasks/router.py backend/tests/test_task_parser.py
git commit -m "feat: add natural language task parser with AI enrichment"
```

---

## Task 6: Goal Decomposer (Goals → Task Suggestions)

**Files:**
- Create: `app/ai/goal_decomposer.py`
- Create: `backend/tests/test_goal_decomposer.py`
- Modify: `app/domains/weekly_summaries/router.py`

- [x] **Step 1: Write failing tests**

Create `backend/tests/test_goal_decomposer.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.goal_decomposer import GoalDecomposer


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_decompose_generates_suggestions():
    items = {
        "items": [
            {
                "type": "task",
                "body_text": "Research Carnatic vocal teachers near Bangalore",
                "parsed_data": {
                    "priority": 3,
                    "estimated_minutes": 60,
                    "effort_level": "medium",
                    "effort_category": "deep_work",
                    "ai_reasoning": "First step toward learning music — research options",
                },
                "goal_id": "goal-1",
            },
            {
                "type": "task",
                "body_text": "Ask Rahul for driving school recommendations",
                "parsed_data": {
                    "priority": 3,
                    "estimated_minutes": 15,
                    "effort_level": "light",
                    "effort_category": "social",
                    "ai_reasoning": "Quick ask — Rahul mentioned a good school last month",
                },
                "goal_id": "goal-2",
            },
        ]
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(items))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        decomposer = GoalDecomposer(llm)
        result = await decomposer.decompose(
            goals=[
                {"id": "goal-1", "name": "Learn music", "description": "Carnatic vocals"},
                {"id": "goal-2", "name": "Learn driving", "description": "Get license"},
            ],
            existing_tasks=[],
            recent_progress=[],
        )

    assert len(result.items) == 2
    assert result.items[0].goal_id == "goal-1"
    assert result.items[1].goal_id == "goal-2"


async def test_decompose_avoids_duplicate_tasks():
    items = {"items": []}

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(items))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        decomposer = GoalDecomposer(llm)
        result = await decomposer.decompose(
            goals=[{"id": "goal-1", "name": "Learn music", "description": "Carnatic vocals"}],
            existing_tasks=[{"title": "Research Carnatic vocal teachers", "goal_id": "goal-1"}],
            recent_progress=[],
        )

    assert len(result.items) == 0
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_goal_decomposer.py -v`

Expected: FAIL — `goal_decomposer` module not found

- [x] **Step 3: Implement goal decomposer**

Create `app/ai/goal_decomposer.py`:

```python
import json
import logging

from app.ai.llm import LiteLLMClient
from app.ai.schemas import FullExtractionResult

logger = logging.getLogger(__name__)

DECOMPOSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Look at the user's active goals and suggest concrete, actionable tasks "
    "that would move each goal forward this week.\n\n"
    "Rules:\n"
    "- Only suggest tasks that are small and completable (under 2 hours)\n"
    "- Do NOT suggest tasks that already exist (see existing tasks list)\n"
    "- Consider recent progress — if the user is actively working on a goal, "
    "suggest the next step. If a goal has been idle, suggest a re-entry step.\n"
    "- Each task must have: type='task', body_text, parsed_data with "
    "{priority, estimated_minutes, effort_level, effort_category, ai_reasoning}, "
    "and goal_id.\n"
    "- effort_level: 'light', 'medium', 'heavy'\n"
    "- effort_category: 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'\n"
    "- Suggest 1-3 tasks per goal, fewer if the goal is well-served by existing tasks.\n"
    "- Return JSON: {items: [...]}\n"
    "- If no tasks are needed, return {items: []}"
)


class GoalDecomposer:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def decompose(
        self,
        goals: list[dict],
        existing_tasks: list[dict],
        recent_progress: list[dict],
    ) -> FullExtractionResult:
        goals_block = json.dumps(goals, indent=2)
        tasks_block = json.dumps(existing_tasks, indent=2) if existing_tasks else "No existing tasks."
        progress_block = json.dumps(recent_progress, indent=2) if recent_progress else "No recent progress."

        user_msg = (
            f"Active goals:\n{goals_block}\n\n"
            f"Existing tasks for these goals:\n{tasks_block}\n\n"
            f"Recent goal progress (last 2 weeks):\n{progress_block}"
        )

        logger.info("Goal decomposition starting goals=%d", len(goals))
        result = await self.llm.complete(
            user_msg, response_model=FullExtractionResult, system_prompt=DECOMPOSE_SYSTEM
        )
        logger.info("Goal decomposition complete items=%d", len(result.items))
        return result
```

- [x] **Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_goal_decomposer.py -v`

Expected: All 2 tests PASS

- [x] **Step 5: Piggyback on weekly summary generation**

In `app/domains/weekly_summaries/router.py`, update the `generate_route` function:

```python
from app.ai.goal_decomposer import GoalDecomposer
from app.ai.llm import LiteLLMClient
from app.config import settings
from app.domains.goals.service import list_goals
from app.domains.suggestions.service import create_suggestion
from app.domains.tasks.service import list_tasks


@router.post("/generate", response_model=WeeklySummaryResponse)
async def generate_route(
    req: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    summary = await generate(db, current_user.id, req.week_start)

    # Piggyback: goal → task decomposition
    try:
        goals = await list_goals(db, current_user.id)
        active_goals = [g for g in goals if g.status == "active"]
        if active_goals:
            llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
            decomposer = GoalDecomposer(llm)

            all_tasks = await list_tasks(db, current_user.id)
            existing = [
                {"title": t.title, "goal_id": t.goal_id}
                for t in all_tasks
                if t.status not in ("done", "skipped")
            ]
            goals_context = [
                {"id": g.id, "name": g.name, "description": g.description}
                for g in active_goals
            ]

            from app.domains.goals.progress_service import list_progress_for_goal
            from datetime import timedelta
            recent_progress = []
            for g in active_goals:
                progress = await list_progress_for_goal(db, current_user.id, g.id)
                cutoff = req.week_start - timedelta(days=14)
                recent = [
                    {"goal_id": g.id, "note": p.note, "sentiment": p.sentiment, "date": str(p.date)}
                    for p in progress
                    if p.date >= cutoff
                ]
                recent_progress.extend(recent)

            result = await decomposer.decompose(goals_context, existing, recent_progress)
            for item in result.items:
                await create_suggestion(db, current_user.id, {
                    "type": item.type,
                    "body_text": item.body_text,
                    "parsed_data": item.parsed_data,
                    "goal_id": item.goal_id,
                    "status": "pending",
                })
            logger.info("Goal decomposition created %d suggestions user=%s", len(result.items), current_user.id)
    except Exception:
        logger.exception("Goal decomposition failed user=%s", current_user.id)

    return WeeklySummaryResponse.model_validate(summary)
```

- [x] **Step 6: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 7: Commit**

```bash
git add backend/app/ai/goal_decomposer.py backend/app/domains/weekly_summaries/router.py backend/tests/test_goal_decomposer.py
git commit -m "feat: add goal decomposer — creates task suggestions from active goals during weekly summary"
```

---

## Task 7: AI Week Arranger

**Files:**
- Create: `app/ai/week_arranger.py`
- Create: `backend/tests/test_week_arranger.py`
- Modify: `app/domains/tasks/router.py`

- [x] **Step 1: Write failing tests**

Create `backend/tests/test_week_arranger.py`:

```python
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.week_arranger import WeekArranger


def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock


async def test_arrange_distributes_tasks():
    arrangements = {
        "arrangements": [
            {
                "task_id": "task-1",
                "suggested_date": "2026-05-06",
                "suggested_time": None,
                "reasoning": "Due tomorrow, high priority",
            },
            {
                "task_id": "task-2",
                "suggested_date": "2026-05-07",
                "suggested_time": None,
                "reasoning": "Medium effort deep work — mid-week slot",
            },
        ]
    }

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(arrangements))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        arranger = WeekArranger(llm)
        result = await arranger.arrange(
            backlog_tasks=[
                {
                    "id": "task-1", "title": "Pay rent", "priority": 1,
                    "effort_level": "light", "effort_category": "admin",
                    "estimated_minutes": 15, "due_date": "2026-05-07",
                },
                {
                    "id": "task-2", "title": "Research music teachers", "priority": 3,
                    "effort_level": "medium", "effort_category": "deep_work",
                    "estimated_minutes": 60, "due_date": None,
                },
            ],
            already_scheduled=[],
            week_start="2026-05-04",
        )

    assert len(result["arrangements"]) == 2
    assert result["arrangements"][0]["task_id"] == "task-1"
    assert result["arrangements"][0]["suggested_date"] == "2026-05-06"


async def test_arrange_empty_backlog():
    arrangements = {"arrangements": []}

    with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json.dumps(arrangements))):
        from app.ai.llm import LiteLLMClient

        llm = LiteLLMClient(model="test", api_key="test")
        arranger = WeekArranger(llm)
        result = await arranger.arrange(backlog_tasks=[], already_scheduled=[], week_start="2026-05-04")

    assert len(result["arrangements"]) == 0
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_week_arranger.py -v`

Expected: FAIL — `week_arranger` module not found

- [x] **Step 3: Implement week arranger**

Create `app/ai/week_arranger.py`:

```python
import json
import logging

from app.ai.llm import LiteLLMClient

logger = logging.getLogger(__name__)

ARRANGE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Distribute the user's backlog tasks across the coming week.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    "- High-priority tasks (1-2) earlier in the week\n"
    "- Spread effort categories across days — don't cluster all 'admin' or 'deep_work' on one day\n"
    "- Respect estimated_minutes — don't overload a day beyond ~6 hours of task time\n"
    "- Leave Sat/Sun lighter unless the user has weekend-appropriate tasks\n"
    "- Mix effort levels within each day — pair a heavy task with light ones\n\n"
    "Return JSON: {arrangements: [{task_id, suggested_date (YYYY-MM-DD), suggested_time (HH:MM or null), reasoning}]}\n"
    "Only include tasks you are scheduling. Skip tasks that are better left in the backlog."
)


class WeekArranger:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def arrange(
        self,
        backlog_tasks: list[dict],
        already_scheduled: list[dict],
        week_start: str,
    ) -> dict:
        if not backlog_tasks:
            return {"arrangements": []}

        backlog_block = json.dumps(backlog_tasks, indent=2)
        scheduled_block = json.dumps(already_scheduled, indent=2) if already_scheduled else "Nothing scheduled yet."

        user_msg = (
            f"Week starting: {week_start}\n\n"
            f"Backlog tasks to schedule:\n{backlog_block}\n\n"
            f"Already scheduled this week:\n{scheduled_block}"
        )

        logger.info("Week arrangement starting backlog=%d", len(backlog_tasks))
        from app.ai.schemas import WeekArrangementResult
        result = await self.llm.complete(
            user_msg, response_model=WeekArrangementResult, system_prompt=ARRANGE_SYSTEM
        )
        logger.info("Week arrangement complete arrangements=%d", len(result.arrangements))
        return {"arrangements": [a.model_dump() for a in result.arrangements]}
```

- [x] **Step 4: Add WeekArrangementResult schema**

In `app/ai/schemas.py`, add:

```python
class ArrangementItem(BaseModel):
    task_id: str
    suggested_date: str
    suggested_time: str | None = None
    reasoning: str


class WeekArrangementResult(BaseModel):
    arrangements: list[ArrangementItem] = []
```

- [x] **Step 5: Add arrange-week endpoint to task router**

In `app/domains/tasks/router.py`, add imports and endpoint:

```python
from app.ai.week_arranger import WeekArranger
from app.domains.tasks.schemas import ArrangeWeekResponse


@router.post("/arrange-week", response_model=ArrangeWeekResponse)
async def arrange_week_route(
    date: DateType = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
    arranger = WeekArranger(llm)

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

    result = await arranger.arrange(backlog_data, scheduled_data, str(date))
    return ArrangeWeekResponse.model_validate(result)
```

- [x] **Step 6: Run tests**

Run: `cd backend && python -m pytest tests/test_week_arranger.py -v`

Expected: All 2 tests PASS

- [x] **Step 7: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 8: Commit**

```bash
git add backend/app/ai/week_arranger.py backend/app/ai/schemas.py backend/app/domains/tasks/router.py backend/tests/test_week_arranger.py
git commit -m "feat: add AI week arranger — distributes backlog tasks across the week"
```

---

## Task 8: Update Extraction Pipeline + Materializer for New Fields

**Files:**
- Modify: `app/ai/schemas.py` (ExtractedTask)
- Modify: `app/ai/prompts.py`
- Modify: `app/domains/suggestions/service.py`
- Modify: `backend/tests/test_extraction.py`

- [x] **Step 1: Update ExtractedTask schema**

In `app/ai/schemas.py`, update the existing `ExtractedTask`:

```python
class ExtractedTask(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: str | None = None
    estimated_minutes: int | None = None
    effort_level: str | None = None
    effort_category: str | None = None
    ai_reasoning: str | None = None
```

- [x] **Step 2: Update extraction prompt**

In `app/ai/prompts.py`, update the `extraction_prompt` function's task section within the system prompt. Find the line:

```python
"  - task: {priority (1-5), due_date (YYYY-MM-DD or null), description, ai_reasoning}\n"
```

Replace with:

```python
"  - task: {priority (1-5), due_date (YYYY-MM-DD or null), description, ai_reasoning, "
"estimated_minutes (int or null — infer: 'call'→15, 'research'→60, 'draft'→45), "
"effort_level ('light'/'medium'/'heavy'), "
"effort_category ('deep_work'/'errand'/'admin'/'creative'/'social'/'exercise')}\n"
```

- [x] **Step 3: Update task materializer**

In `app/domains/suggestions/service.py`, update `_materialize_task`:

```python
def _materialize_task(db: AsyncSession, user_id: str, suggestion: Suggestion) -> Task:
    parsed = suggestion.parsed_data
    task = Task(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        goal_id=suggestion.goal_id,
        title=suggestion.body_text,
        description=parsed.get("description"),
        priority=parsed.get("priority", 3),
        status="confirmed",
        due_date=_parse_date(parsed.get("due_date")),
        ai_reasoning=parsed.get("ai_reasoning"),
        estimated_minutes=parsed.get("estimated_minutes"),
        effort_level=parsed.get("effort_level"),
        effort_category=parsed.get("effort_category"),
    )
    db.add(task)
    return task
```

- [x] **Step 4: Run existing extraction tests**

Run: `cd backend && python -m pytest tests/test_extraction.py tests/domains/test_suggestions.py -v`

Expected: All tests pass (existing tests don't check for new fields, but shouldn't break)

- [x] **Step 5: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 6: Commit**

```bash
git add backend/app/ai/schemas.py backend/app/ai/prompts.py backend/app/domains/suggestions/service.py
git commit -m "feat: extend extraction pipeline with effort/estimate fields and update materializer"
```

---

## Task 9: Backend Widgets — task_backlog_peek + task_patterns

**Files:**
- Create: `app/widgets/task_backlog_peek.py`
- Create: `app/widgets/task_patterns.py`
- Modify: `app/widgets/router.py`

- [x] **Step 1: Implement task_backlog_peek widget**

Create `app/widgets/task_backlog_peek.py`:

```python
import logging
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "task_backlog_peek", user_id)
    today = date.today()

    unscheduled = await db.execute(
        select(func.count()).where(Task.user_id == user_id, Task.status == "confirmed")
    )
    unscheduled_count = unscheduled.scalar() or 0

    overdue = await db.execute(
        select(func.count()).where(
            Task.user_id == user_id,
            Task.status == "scheduled",
            Task.scheduled_date < today,
        )
    )
    overdue_count = overdue.scalar() or 0

    oldest_overdue = None
    if overdue_count > 0:
        result = await db.execute(
            select(Task)
            .where(Task.user_id == user_id, Task.status == "scheduled", Task.scheduled_date < today)
            .order_by(Task.scheduled_date.asc())
            .limit(1)
        )
        task = result.scalar_one_or_none()
        if task:
            days = (today - task.scheduled_date).days
            oldest_overdue = {"title": task.title, "days_overdue": days}

    return {
        "unscheduled": unscheduled_count,
        "overdue": overdue_count,
        "oldest_overdue": oldest_overdue,
    }
```

- [x] **Step 2: Implement task_patterns widget**

Create `app/widgets/task_patterns.py`:

```python
import logging
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.models import Task

logger = logging.getLogger(__name__)


async def fetch(db: AsyncSession, user_id: str) -> dict:
    logger.debug("Computing %s widget user=%s", "task_patterns", user_id)
    today = date.today()
    four_weeks_ago = today - timedelta(days=28)

    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status == "done",
            Task.completed_at is not None,
            Task.completed_at >= four_weeks_ago,
        )
    )
    done_tasks = list(result.scalars().all())

    completions_by_day: dict[int, int] = {}
    for t in done_tasks:
        if t.completed_at:
            day = t.completed_at.weekday()
            completions_by_day[day] = completions_by_day.get(day, 0) + 1

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    best_days = sorted(completions_by_day, key=completions_by_day.get, reverse=True)[:3]
    best_day_names = [day_names[d] for d in best_days] if best_days else []

    deferred_result = await db.execute(
        select(func.count()).where(
            Task.user_id == user_id, Task.deferred_count >= 2
        )
    )
    frequently_deferred = deferred_result.scalar() or 0

    patterns = []
    if best_day_names:
        patterns.append(f"You complete more tasks on {', '.join(best_day_names)}.")
    if frequently_deferred > 0:
        patterns.append(f"{frequently_deferred} tasks deferred more than twice.")

    return {"patterns": patterns, "completions_by_day": completions_by_day}
```

- [x] **Step 3: Register widgets in router**

In `app/widgets/router.py`, add imports:

```python
from app.widgets import task_backlog_peek, task_patterns
```

Add routes:

```python
@router.get("/task-backlog-peek")
async def task_backlog_peek_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await task_backlog_peek.fetch(db, current_user.id)


@router.get("/task-patterns")
async def task_patterns_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await task_patterns.fetch(db, current_user.id)
```

- [x] **Step 4: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 5: Commit**

```bash
git add backend/app/widgets/task_backlog_peek.py backend/app/widgets/task_patterns.py backend/app/widgets/router.py
git commit -m "feat: add task_backlog_peek and task_patterns companion rail widgets"
```

---

## Task 10: Frontend Types + API Client

**Files:**
- Modify: `frontend/src/types/api.ts`
- Create: `frontend/src/api/tasks.ts`

- [x] **Step 1: Add Task types**

In `frontend/src/types/api.ts`, add:

```typescript
export interface Task {
  id: string;
  user_id: string;
  title: string;
  description: string | null;
  priority: number;
  status: string;
  due_date: string | null;
  goal_id: string | null;
  source_id: string | null;
  ai_reasoning: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  completed_at: string | null;
  deferred_count: number;
  created_at: string;
  updated_at: string;
}

export interface TaskCreate {
  title: string;
  description?: string;
  priority?: number;
  due_date?: string;
  goal_id?: string;
  estimated_minutes?: number;
  effort_level?: string;
  effort_category?: string;
  scheduled_date?: string;
  scheduled_time?: string;
}

export interface TaskEvent {
  id: string;
  task_id: string;
  from_status: string;
  to_status: string;
  reason: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ParsedTask {
  title: string;
  description: string | null;
  priority: number;
  due_date: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  goal_id: string | null;
  ai_reasoning: string | null;
}

export interface ArrangementItem {
  task_id: string;
  suggested_date: string;
  suggested_time: string | null;
  reasoning: string;
}

export interface ArrangeWeekResponse {
  arrangements: ArrangementItem[];
}
```

Update the `PageId` type:

```typescript
export type PageId = "today" | "journal" | "goals" | "progress" | "weekly_summary" | "tasks";
```

- [x] **Step 2: Create tasks API client**

Create `frontend/src/api/tasks.ts`:

```typescript
import type { ArrangeWeekResponse, ParsedTask, Task, TaskCreate, TaskEvent } from "../types/api";
import api from "./client";

export async function listWeekTasks(date: string): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/week", { params: { date } });
  return res.data;
}

export async function listBacklog(): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/backlog");
  return res.data;
}

export async function createTask(data: TaskCreate): Promise<Task> {
  const res = await api.post<Task>("/tasks", data);
  return res.data;
}

export async function parseTask(text: string): Promise<ParsedTask> {
  const res = await api.post<ParsedTask>("/tasks/parse", { text });
  return res.data;
}

export async function scheduleTask(
  id: string,
  scheduledDate: string,
  scheduledTime?: string
): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}/schedule`, {
    scheduled_date: scheduledDate,
    scheduled_time: scheduledTime,
  });
  return res.data;
}

export async function startTask(id: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/start`);
  return res.data;
}

export async function completeTask(id: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/complete`);
  return res.data;
}

export async function skipTask(id: string, reason?: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/skip`, { reason });
  return res.data;
}

export async function deferTask(
  id: string,
  newDate?: string,
  reason?: string
): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/defer`, {
    new_date: newDate,
    reason,
  });
  return res.data;
}

export async function getTaskEvents(id: string): Promise<TaskEvent[]> {
  const res = await api.get<TaskEvent[]>(`/tasks/${id}/events`);
  return res.data;
}

export async function arrangeWeek(date: string): Promise<ArrangeWeekResponse> {
  const res = await api.post<ArrangeWeekResponse>("/tasks/arrange-week", null, {
    params: { date },
  });
  return res.data;
}

export async function updateGoalStatus(
  goalId: string,
  status: "active" | "inactive" | "completed"
): Promise<void> {
  await api.patch(`/goals/${goalId}/status`, { status });
}
```

- [x] **Step 3: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/tasks.ts
git commit -m "feat: add Task types and API client for frontend"
```

---

## Task 11: Frontend — Tasks Page (Week View + Core Components)

**Files:**
- Create: `frontend/src/pages/Tasks.tsx`
- Create: `frontend/src/components/WeekStrip.tsx`
- Create: `frontend/src/components/DaySection.tsx`
- Create: `frontend/src/components/TaskCard.tsx`
- Create: `frontend/src/hooks/useWeekTasks.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/TopNav.tsx`
- Modify: `frontend/src/components/CompanionRail.tsx`

This is the largest frontend task. It wires together the week view, task cards, and page routing. The implementation details for each component should follow the patterns established in the existing codebase (functional components, Tailwind, hooks for data fetching).

- [x] **Step 1: Create useWeekTasks hook**

Create `frontend/src/hooks/useWeekTasks.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";
import { listWeekTasks } from "../api/tasks";
import type { Task } from "../types/api";

export function useWeekTasks(weekStart: string) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listWeekTasks(weekStart);
      setTasks(data);
    } finally {
      setLoading(false);
    }
  }, [weekStart]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { tasks, loading, refresh };
}
```

- [x] **Step 2: Create TaskCard component**

Create `frontend/src/components/TaskCard.tsx`:

```tsx
import { completeTask } from "../api/tasks";
import type { Task } from "../types/api";

interface Props {
  task: Task;
  onUpdate: () => void;
  onOpenDetail: (task: Task) => void;
}

export function TaskCard({ task, onUpdate, onOpenDetail }: Props) {
  const isDone = task.status === "done";
  const isHighPriority = task.priority <= 2;
  const isAiSuggested = task.ai_reasoning !== null;

  async function handleCheck() {
    if (!isDone) {
      await completeTask(task.id);
      onUpdate();
    }
  }

  const borderClass = isHighPriority
    ? "border-l-[3px] border-l-accent-red"
    : isAiSuggested
      ? "border-l-[3px] border-l-accent-gold bg-[#fffdf9]"
      : "";

  return (
    <div
      className={`bg-bg-card border border-border-default rounded-lg p-3 flex items-start gap-3 cursor-pointer hover:border-border-focus transition-colors ${borderClass} ${isDone ? "opacity-50" : ""}`}
    >
      <button
        onClick={handleCheck}
        className={`w-[18px] h-[18px] rounded-full border-[1.5px] shrink-0 mt-0.5 flex items-center justify-center transition-colors ${
          isDone
            ? "bg-accent-gold border-accent-gold"
            : "border-border-default hover:border-accent-gold"
        }`}
      >
        {isDone && <span className="text-white text-[10px]">✓</span>}
      </button>

      <div
        className="flex-1 min-w-0"
        onClick={() => onOpenDetail(task)}
      >
        <p className={`text-[13px] leading-snug ${isDone ? "line-through text-text-dim" : "text-text-primary"}`}>
          {task.title}
        </p>

        <div className="flex flex-wrap gap-1.5 mt-1">
          {isHighPriority && (
            <span className="text-[9px] uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-[#fdf0ec] text-accent-red">
              P{task.priority}
            </span>
          )}
          {task.priority >= 4 && (
            <span className="text-[9px] uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-[#fdf0ec] text-accent-red">
              P{task.priority}
            </span>
          )}
          {task.goal_id && (
            <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
              ↳ goal
            </span>
          )}
          {task.effort_level && task.effort_category && (
            <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              {task.effort_level} · {task.effort_category}
            </span>
          )}
        </div>

        {isAiSuggested && task.ai_reasoning && (
          <p className="text-[11px] text-text-dim italic mt-1">
            &ldquo;{task.ai_reasoning}&rdquo;
          </p>
        )}
      </div>

      {task.estimated_minutes && (
        <span className="text-[11px] text-text-dim shrink-0 mt-0.5">
          ~{task.estimated_minutes}m
        </span>
      )}
    </div>
  );
}
```

- [x] **Step 3: Create WeekStrip component**

Create `frontend/src/components/WeekStrip.tsx`:

```tsx
import type { Task } from "../types/api";

interface Props {
  weekStart: Date;
  tasks: Task[];
  onDayClick: (date: string) => void;
}

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function WeekStrip({ weekStart, tasks, onDayClick }: Props) {
  const today = new Date().toISOString().split("T")[0];

  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(weekStart);
    d.setDate(d.getDate() + i);
    return d.toISOString().split("T")[0];
  });

  function tasksForDay(dateStr: string) {
    return tasks.filter((t) => t.scheduled_date === dateStr);
  }

  return (
    <div className="flex border-b border-border-default mb-6">
      {days.map((dateStr, i) => {
        const dayTasks = tasksForDay(dateStr);
        const isToday = dateStr === today;
        const dayNum = new Date(dateStr).getDate();

        return (
          <button
            key={dateStr}
            onClick={() => onDayClick(dateStr)}
            className={`flex-1 text-center py-2.5 border-b-2 transition-colors ${
              isToday
                ? "text-text-primary font-medium border-accent-gold"
                : "text-text-muted border-transparent hover:text-text-primary"
            }`}
          >
            <span className="block text-[9px] uppercase tracking-wider">
              {DAY_NAMES[i]}
            </span>
            <span className="block text-sm mt-0.5">{dayNum}</span>
            <div className="flex gap-[3px] justify-center mt-1 h-1.5">
              {dayTasks.slice(0, 5).map((t) => (
                <div
                  key={t.id}
                  className={`w-[5px] h-[5px] rounded-full ${
                    t.priority <= 2
                      ? "bg-accent-red"
                      : "bg-accent-gold"
                  }`}
                />
              ))}
            </div>
          </button>
        );
      })}
    </div>
  );
}
```

- [x] **Step 4: Create DaySection component**

Create `frontend/src/components/DaySection.tsx`:

```tsx
import type { Task } from "../types/api";
import { TaskCard } from "./TaskCard";

interface Props {
  date: string;
  tasks: Task[];
  isToday: boolean;
  onUpdate: () => void;
  onOpenDetail: (task: Task) => void;
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function DaySection({ date, tasks, isToday, onUpdate, onOpenDetail }: Props) {
  const d = new Date(date + "T00:00:00");
  const dayName = WEEKDAYS[d.getDay()];
  const monthName = MONTHS[d.getMonth()];
  const dayNum = d.getDate();

  return (
    <div className="mb-7" id={`day-${date}`}>
      <div className="flex justify-between items-center mb-3">
        <span className="text-[10px] uppercase tracking-wider text-text-dim">
          {dayName}, {monthName} {dayNum}
          {isToday && " — Today"}
        </span>
        <span className="text-[10px] text-text-dim">
          {tasks.length} {tasks.length === 1 ? "task" : "tasks"}
        </span>
      </div>

      <div className="space-y-2">
        {tasks.map((task) => (
          <TaskCard
            key={task.id}
            task={task}
            onUpdate={onUpdate}
            onOpenDetail={onOpenDetail}
          />
        ))}
      </div>
    </div>
  );
}
```

- [x] **Step 5: Create Tasks page**

Create `frontend/src/pages/Tasks.tsx`:

```tsx
import { useMemo, useState } from "react";
import { arrangeWeek } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { WeekStrip } from "../components/WeekStrip";
import { useWeekTasks } from "../hooks/useWeekTasks";
import type { Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

function formatDate(d: Date): string {
  return d.toISOString().split("T")[0];
}

export default function Tasks() {
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatDate(monday);
  const { tasks, loading, refresh } = useWeekTasks(weekStart);
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const [arranging, setArranging] = useState(false);

  const today = formatDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatDate(d);
      }),
    [monday]
  );

  const tasksByDay = useMemo(() => {
    const map: Record<string, Task[]> = {};
    for (const d of days) map[d] = [];
    for (const t of tasks) {
      if (t.scheduled_date && map[t.scheduled_date]) {
        map[t.scheduled_date].push(t);
      }
    }
    return map;
  }, [tasks, days]);

  function scrollToDay(date: string) {
    document.getElementById(`day-${date}`)?.scrollIntoView({ behavior: "smooth" });
  }

  async function handleArrange() {
    setArranging(true);
    try {
      await arrangeWeek(weekStart);
      await refresh();
    } finally {
      setArranging(false);
    }
  }

  const weekEnd = new Date(monday);
  weekEnd.setDate(weekEnd.getDate() + 6);
  const headerRange = `${monday.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${weekEnd.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;

  return (
    <div>
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="font-serif text-[26px] font-normal tracking-tight">
            This Week
          </h1>
          <p className="text-[13px] text-text-muted mt-1">{headerRange}</p>
        </div>
        <div className="flex gap-2.5">
          <button
            onClick={handleArrange}
            disabled={arranging}
            className="bg-transparent text-text-muted border border-border-default px-3.5 py-2 rounded-[5px] text-xs hover:bg-bg-chip disabled:opacity-50"
          >
            {arranging ? "Arranging…" : "Arrange my week"}
          </button>
          <button className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium">
            + Add
          </button>
        </div>
      </div>

      <WeekStrip weekStart={monday} tasks={tasks} onDayClick={scrollToDay} />

      {loading ? (
        <p className="text-text-dim text-sm italic">Loading tasks…</p>
      ) : (
        days
          .filter((d) => (tasksByDay[d]?.length ?? 0) > 0 || d >= today)
          .map((d) => (
            <DaySection
              key={d}
              date={d}
              tasks={tasksByDay[d] ?? []}
              isToday={d === today}
              onUpdate={refresh}
              onOpenDetail={setDetailTask}
            />
          ))
      )}
    </div>
  );
}
```

- [x] **Step 6: Add route in App.tsx**

In `frontend/src/App.tsx`, add import and route:

```tsx
import Tasks from "./pages/Tasks";
```

Add inside the protected routes, after the weekly-summary route:

```tsx
<Route path="/tasks" element={<Tasks />} />
```

- [x] **Step 7: Update TopNav with Plan verb**

In `frontend/src/components/TopNav.tsx`, add "Plan" to the verb navigation with "Tasks" as its destination. Follow the existing pattern for verb dropdowns (Today, Reflect, Track).

Add to the nav links array:

```tsx
{ label: "Plan", items: [{ label: "Tasks", path: "/tasks" }] }
```

- [x] **Step 8: Update CompanionRail page mapping**

In `frontend/src/components/CompanionRail.tsx`, add to `PATH_TO_PAGE`:

```typescript
"/tasks": "tasks",
```

- [x] **Step 9: Start dev server and verify the page renders**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`

Open `http://localhost:5173/tasks` — verify the week view renders with the week strip, day sections, and "Arrange my week" button.

- [x] **Step 10: Commit**

```bash
git add frontend/src/pages/Tasks.tsx frontend/src/components/WeekStrip.tsx frontend/src/components/DaySection.tsx frontend/src/components/TaskCard.tsx frontend/src/hooks/useWeekTasks.ts frontend/src/App.tsx frontend/src/components/TopNav.tsx frontend/src/components/CompanionRail.tsx
git commit -m "feat: add Tasks page with week view, day sections, task cards"
```

---

## Task 12: Frontend — Task Detail Modal

**Files:**
- Create: `frontend/src/components/TaskDetailModal.tsx`
- Modify: `frontend/src/pages/Tasks.tsx`

- [x] **Step 1: Create TaskDetailModal**

Create `frontend/src/components/TaskDetailModal.tsx`:

```tsx
import { useEffect, useState } from "react";
import { completeTask, deferTask, getTaskEvents, skipTask, startTask } from "../api/tasks";
import type { Task, TaskEvent } from "../types/api";

interface Props {
  task: Task;
  onClose: () => void;
  onUpdate: () => void;
}

export function TaskDetailModal({ task, onClose, onUpdate }: Props) {
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [deferDate, setDeferDate] = useState("");
  const [deferReason, setDeferReason] = useState("");
  const [skipReason, setSkipReason] = useState("");
  const [showDefer, setShowDefer] = useState(false);
  const [showSkip, setShowSkip] = useState(false);

  useEffect(() => {
    getTaskEvents(task.id).then(setEvents);
  }, [task.id]);

  async function handleStart() {
    await startTask(task.id);
    onUpdate();
    onClose();
  }

  async function handleComplete() {
    await completeTask(task.id);
    onUpdate();
    onClose();
  }

  async function handleDefer() {
    await deferTask(task.id, deferDate || undefined, deferReason || undefined);
    onUpdate();
    onClose();
  }

  async function handleSkip() {
    await skipTask(task.id, skipReason || undefined);
    onUpdate();
    onClose();
  }

  return (
    <div
      className="fixed inset-0 bg-black/20 flex items-center justify-center z-50"
      onClick={onClose}
    >
      <div
        className="bg-bg-card border border-border-default rounded-lg w-[480px] max-h-[80vh] overflow-y-auto shadow-lg"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex justify-between items-start p-5 border-b border-border-subtle">
          <h2 className="font-serif text-lg font-normal">{task.title}</h2>
          <button onClick={onClose} className="text-text-dim hover:text-text-primary text-lg">
            ✕
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* Status + actions */}
          <div>
            <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
              Status: {task.status}
            </span>
            <div className="flex gap-2 flex-wrap">
              {task.status === "scheduled" && (
                <button onClick={handleStart} className="bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium">
                  Start
                </button>
              )}
              {(task.status === "in_progress" || task.status === "scheduled") && (
                <button onClick={handleComplete} className="bg-text-primary text-bg-page px-3 py-1.5 rounded text-xs font-medium">
                  Complete
                </button>
              )}
              {(task.status === "scheduled" || task.status === "in_progress") && (
                <>
                  <button
                    onClick={() => setShowDefer(!showDefer)}
                    className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
                  >
                    Defer
                  </button>
                  <button
                    onClick={() => setShowSkip(!showSkip)}
                    className="border border-border-default text-text-muted px-3 py-1.5 rounded text-xs"
                  >
                    Skip
                  </button>
                </>
              )}
            </div>

            {showDefer && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="date"
                  value={deferDate}
                  onChange={(e) => setDeferDate(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="New date (optional)"
                />
                <input
                  type="text"
                  value={deferReason}
                  onChange={(e) => setDeferReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button onClick={handleDefer} className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs">
                  Confirm defer
                </button>
              </div>
            )}

            {showSkip && (
              <div className="mt-3 p-3 bg-bg-page rounded border border-border-subtle space-y-2">
                <input
                  type="text"
                  value={skipReason}
                  onChange={(e) => setSkipReason(e.target.value)}
                  className="w-full border border-border-default rounded px-2 py-1 text-xs"
                  placeholder="Reason (optional)"
                />
                <button onClick={handleSkip} className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs">
                  Confirm skip
                </button>
              </div>
            )}
          </div>

          {/* Fields */}
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <span className="text-text-dim block mb-1">Priority</span>
              <span className="text-text-primary">P{task.priority}</span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Estimate</span>
              <span className="text-text-primary">
                {task.estimated_minutes ? `~${task.estimated_minutes}m` : "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Effort</span>
              <span className="text-text-primary">
                {task.effort_level && task.effort_category
                  ? `${task.effort_level} · ${task.effort_category}`
                  : "—"}
              </span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Due date</span>
              <span className="text-text-primary">{task.due_date ?? "—"}</span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Scheduled</span>
              <span className="text-text-primary">{task.scheduled_date ?? "—"}</span>
            </div>
            <div>
              <span className="text-text-dim block mb-1">Deferred</span>
              <span className="text-text-primary">{task.deferred_count}×</span>
            </div>
          </div>

          {task.ai_reasoning && (
            <div>
              <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-1">
                AI Reasoning
              </span>
              <p className="text-xs text-text-secondary italic">{task.ai_reasoning}</p>
            </div>
          )}

          {/* Event history */}
          {events.length > 0 && (
            <div>
              <span className="text-[10px] uppercase tracking-wider text-text-dim block mb-2">
                History
              </span>
              <div className="space-y-1.5">
                {events.map((e) => (
                  <div key={e.id} className="text-[11px] text-text-muted">
                    <span className="text-text-dim">
                      {new Date(e.created_at).toLocaleDateString()}
                    </span>{" "}
                    {e.from_status} → {e.to_status}
                    {e.reason && (
                      <span className="italic"> — {e.reason}</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
```

- [x] **Step 2: Wire modal into Tasks page**

In `frontend/src/pages/Tasks.tsx`, add import and render:

```tsx
import { TaskDetailModal } from "../components/TaskDetailModal";
```

Add at the bottom of the JSX, before the closing `</div>`:

```tsx
{detailTask && (
  <TaskDetailModal
    task={detailTask}
    onClose={() => setDetailTask(null)}
    onUpdate={refresh}
  />
)}
```

- [x] **Step 3: Test in browser**

Open `http://localhost:5173/tasks`, click a task title → modal should open with fields, status buttons, and event history.

- [x] **Step 4: Commit**

```bash
git add frontend/src/components/TaskDetailModal.tsx frontend/src/pages/Tasks.tsx
git commit -m "feat: add task detail modal with status transitions and event history"
```

---

## Task 13: Frontend — Backlog Panel + Inline Task Input

**Files:**
- Create: `frontend/src/components/BacklogPanel.tsx`
- Create: `frontend/src/components/InlineTaskInput.tsx`
- Create: `frontend/src/hooks/useBacklog.ts`
- Modify: `frontend/src/components/CompanionRail.tsx`
- Modify: `frontend/src/pages/Tasks.tsx`

- [x] **Step 1: Create useBacklog hook**

Create `frontend/src/hooks/useBacklog.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";
import { listBacklog } from "../api/tasks";
import type { Task } from "../types/api";

export function useBacklog() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listBacklog();
      setTasks(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { tasks, loading, refresh };
}
```

- [x] **Step 2: Create BacklogPanel component**

Create `frontend/src/components/BacklogPanel.tsx`:

```tsx
import type { Task } from "../types/api";

interface Props {
  tasks: Task[];
  loading: boolean;
  onClose: () => void;
  onTaskClick: (task: Task) => void;
}

export function BacklogPanel({ tasks, loading, onClose, onTaskClick }: Props) {
  const today = new Date().toISOString().split("T")[0];
  const overdue = tasks.filter(
    (t) => t.status === "scheduled" && t.scheduled_date && t.scheduled_date < today
  );
  const unscheduled = tasks.filter((t) => t.status === "confirmed");

  return (
    <div className="flex flex-col h-full">
      <div className="flex justify-between items-center px-6 py-4 border-b border-border-subtle">
        <h2 className="font-serif text-lg font-normal">Backlog</h2>
        <button onClick={onClose} className="text-text-dim hover:text-text-primary text-lg">
          ✕
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4">
        {loading ? (
          <p className="text-xs text-text-dim italic">Loading…</p>
        ) : (
          <>
            {overdue.length > 0 && (
              <>
                <p className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
                  Overdue ({overdue.length})
                </p>
                {overdue.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => onTaskClick(t)}
                    className="w-full text-left p-2.5 border border-border-default border-l-[3px] border-l-accent-red rounded-md mb-1.5 hover:border-border-focus transition-colors"
                  >
                    <p className="text-xs text-text-primary">{t.title}</p>
                    <p className="text-[9px] text-accent-red mt-0.5">
                      due {t.scheduled_date}
                    </p>
                  </button>
                ))}
              </>
            )}

            {unscheduled.length > 0 && (
              <>
                <p className="text-[9px] uppercase tracking-wider text-text-dim mb-2 mt-4">
                  Unscheduled ({unscheduled.length})
                </p>
                {unscheduled.map((t) => (
                  <button
                    key={t.id}
                    onClick={() => onTaskClick(t)}
                    className="w-full text-left p-2.5 border border-border-default rounded-md mb-1.5 hover:border-border-focus transition-colors"
                  >
                    <p className="text-xs text-text-primary">{t.title}</p>
                    <div className="flex gap-1.5 mt-1">
                      {t.goal_id && (
                        <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
                          ↳ goal
                        </span>
                      )}
                      <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                        P{t.priority}
                      </span>
                    </div>
                  </button>
                ))}
              </>
            )}

            {overdue.length === 0 && unscheduled.length === 0 && (
              <p className="text-xs text-text-dim italic">Backlog is empty.</p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
```

- [x] **Step 3: Create InlineTaskInput component**

Create `frontend/src/components/InlineTaskInput.tsx`:

```tsx
import { useState } from "react";
import { createTask, parseTask } from "../api/tasks";
import type { ParsedTask } from "../types/api";

interface Props {
  scheduledDate?: string;
  onCreated: () => void;
}

export function InlineTaskInput({ scheduledDate, onCreated }: Props) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<ParsedTask | null>(null);
  const [parsing, setParsing] = useState(false);

  async function handleParse() {
    if (!text.trim()) return;
    setParsing(true);
    try {
      const parsed = await parseTask(text);
      setPreview(parsed);
    } finally {
      setParsing(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    await createTask({
      title: preview.title,
      description: preview.description ?? undefined,
      priority: preview.priority,
      due_date: preview.due_date ?? undefined,
      goal_id: preview.goal_id ?? undefined,
      estimated_minutes: preview.estimated_minutes ?? undefined,
      effort_level: preview.effort_level ?? undefined,
      effort_category: preview.effort_category ?? undefined,
      scheduled_date: scheduledDate ?? preview.scheduled_date ?? undefined,
      scheduled_time: preview.scheduled_time ?? undefined,
    });
    setText("");
    setPreview(null);
    setOpen(false);
    onCreated();
  }

  function handleCancel() {
    setText("");
    setPreview(null);
    setOpen(false);
  }

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="text-xs text-text-dim hover:text-text-primary py-2 px-4 rounded-lg hover:bg-bg-card transition-colors"
      >
        + Add a task{scheduledDate ? " for this day" : ""}
      </button>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <input
          autoFocus
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") handleParse();
            if (e.key === "Escape") handleCancel();
          }}
          placeholder="Type naturally: call amma tomorrow ~15m"
          className="flex-1 border border-dashed border-border-focus rounded px-2 py-1.5 text-[13px] bg-[#fffdf9] focus:outline-none"
        />
      </div>

      {parsing && <p className="text-xs text-text-dim italic">Parsing…</p>}

      {preview && (
        <div className="bg-bg-card border border-border-default rounded-lg p-3 space-y-2">
          <p className="text-[13px] text-text-primary font-medium">{preview.title}</p>
          <div className="flex flex-wrap gap-1.5 text-[9px]">
            <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              P{preview.priority}
            </span>
            {preview.estimated_minutes && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                ~{preview.estimated_minutes}m
              </span>
            )}
            {preview.effort_level && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                {preview.effort_level} · {preview.effort_category}
              </span>
            )}
            {preview.due_date && (
              <span className="px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
                due {preview.due_date}
              </span>
            )}
          </div>
          {preview.ai_reasoning && (
            <p className="text-[11px] text-text-dim italic">{preview.ai_reasoning}</p>
          )}
          <div className="flex gap-2">
            <button
              onClick={handleConfirm}
              className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs font-medium"
            >
              Confirm
            </button>
            <button
              onClick={handleCancel}
              className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
```

- [x] **Step 4: Wire InlineTaskInput into DaySection**

In `frontend/src/components/DaySection.tsx`, add import and render at the bottom of each day:

```tsx
import { InlineTaskInput } from "./InlineTaskInput";
```

Add after the task cards `</div>`:

```tsx
<InlineTaskInput scheduledDate={date} onCreated={onUpdate} />
```

- [x] **Step 5: Test in browser**

Open `http://localhost:5173/tasks`:
- Click "+ Add a task for this day" → type "call amma tomorrow ~15m" → Enter → preview card appears → Confirm
- Verify task appears in the day section

- [x] **Step 6: Commit**

```bash
git add frontend/src/components/BacklogPanel.tsx frontend/src/components/InlineTaskInput.tsx frontend/src/hooks/useBacklog.ts frontend/src/components/DaySection.tsx
git commit -m "feat: add backlog panel, inline task creation with NL parsing"
```

---

## Task 14: Frontend — Goals Page Active/Inactive Sections

**Files:**
- Modify: `frontend/src/pages/Goals.tsx`
- Modify: `frontend/src/api/tasks.ts` (already has updateGoalStatus)

- [x] **Step 1: Update Goals page**

In `frontend/src/pages/Goals.tsx`, update to show two sections — active goals as full cards, inactive goals as a compact list below. Add a three-dot menu to each goal card with "Deactivate" / "Mark complete" options. For inactive goals, show "Activate" / "Mark complete".

Use the existing `GoalCard` component for active goals. Add a compact row for inactive goals:

```tsx
import { updateGoalStatus } from "../api/tasks";
```

Add sections for active and inactive:

```tsx
const activeGoals = goals.filter((g) => g.status === "active");
const inactiveGoals = goals.filter((g) => g.status === "inactive");
```

Render inactive section below active:

```tsx
{inactiveGoals.length > 0 && (
  <div className="mt-8 pt-6 border-t border-border-subtle">
    <p className="text-[10px] uppercase tracking-wider text-text-dim mb-3">
      Inactive
    </p>
    <div className="flex flex-wrap gap-2">
      {inactiveGoals.map((g) => (
        <button
          key={g.id}
          onClick={async () => {
            await updateGoalStatus(g.id, "active");
            refresh();
          }}
          className="text-xs text-text-muted px-3 py-1.5 rounded-full border border-border-default hover:border-accent-gold hover:text-accent-gold transition-colors"
        >
          {g.name}
        </button>
      ))}
    </div>
  </div>
)}
```

- [x] **Step 2: Test in browser**

Open `http://localhost:5173/goals` — verify active/inactive sections render correctly.

- [x] **Step 3: Commit**

```bash
git add frontend/src/pages/Goals.tsx
git commit -m "feat: add active/inactive goal sections with status toggle"
```

---

## Task 15: Frontend — Resizable Companion Rail

**Files:**
- Modify: `frontend/src/components/CompanionRail.tsx`
- Modify: `frontend/src/types/api.ts` (UserSettings)
- Modify: `frontend/src/api/settings.ts`

- [x] **Step 1: Add rail_width to settings type**

In `frontend/src/types/api.ts`, add `rail_width` to `UserSettings`:

```typescript
export interface UserSettings {
  id: string;
  push_level: number;
  enabled_widgets: string[];
  rail_collapsed_by_page: Record<string, boolean>;
  rail_width?: number;
}

export interface UserSettingsUpdate {
  push_level?: number;
  enabled_widgets?: string[];
  rail_collapsed_by_page?: Record<string, boolean>;
  rail_width?: number;
}
```

- [x] **Step 2: Add resize handle to CompanionRail**

In `frontend/src/components/CompanionRail.tsx`, add a resize handle on the left edge:

```tsx
const [railWidth, setRailWidth] = useState(settings?.rail_width ?? 260);
const [resizing, setResizing] = useState(false);

function handleMouseDown(e: React.MouseEvent) {
  e.preventDefault();
  setResizing(true);
  const startX = e.clientX;
  const startWidth = railWidth;

  function handleMouseMove(ev: MouseEvent) {
    const delta = startX - ev.clientX;
    const newWidth = Math.min(400, Math.max(200, startWidth + delta));
    setRailWidth(newWidth);
  }

  function handleMouseUp() {
    setResizing(false);
    document.removeEventListener("mousemove", handleMouseMove);
    document.removeEventListener("mouseup", handleMouseUp);
    update({ rail_width: railWidth });
  }

  document.addEventListener("mousemove", handleMouseMove);
  document.addEventListener("mouseup", handleMouseUp);
}
```

Update the aside element to use dynamic width:

```tsx
<aside
  className="shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative"
  style={{ width: `${railWidth}px` }}
>
  {/* Resize handle */}
  <div
    onMouseDown={handleMouseDown}
    className="hidden md:block absolute left-0 top-0 bottom-0 w-1 cursor-col-resize hover:bg-accent-gold-pale transition-colors"
  />
  {/* ... rest of rail content */}
</aside>
```

- [x] **Step 3: Add rail_width to backend settings model if needed**

In `backend/app/domains/settings/models.py`, check if `rail_width` needs to be added. If the settings model uses a JSON column for flexible storage, no change needed. If it uses explicit columns, add:

```python
rail_width: Mapped[int] = mapped_column(Integer, nullable=False, default=260)
```

- [x] **Step 4: Test in browser**

Open any page — drag the left edge of the companion rail. Verify it resizes between 200px and 400px and persists on reload.

- [x] **Step 5: Commit**

```bash
git add frontend/src/components/CompanionRail.tsx frontend/src/types/api.ts
git commit -m "feat: add resizable companion rail — drag to resize, persisted per user"
```

---

## Task 16: Final Integration Test + Lint

- [x] **Step 1: Run full backend test suite**

Run: `cd backend && python -m pytest tests/ -v`

Expected: All tests pass

- [x] **Step 2: Run backend linter**

Run: `cd backend && ruff check . && ruff format --check .`

Expected: No lint errors. If there are, fix them.

- [x] **Step 3: Run frontend type check**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors

- [x] **Step 4: Run frontend linter**

Run: `cd frontend && npx eslint src/`

Expected: No lint errors

- [x] **Step 5: Manual smoke test**

Open `http://localhost:5173/tasks`:
1. Create a task via inline input ("call amma tomorrow ~15m")
2. Verify it appears with parsed fields
3. Click task → modal opens with correct data
4. Complete a task → checkbox fills, status changes
5. Check backlog in companion rail
6. Click "Arrange my week" (needs tasks in backlog)
7. Navigate to Goals → verify active/inactive sections
8. Resize companion rail → verify it persists

- [x] **Step 6: Commit any remaining fixes**

```bash
git add -A
git commit -m "fix: lint and integration fixes for task manager"
```

---

## Task 17: Goal Nudge Suggestions (Spec §3.7 + §5.2)

**Files:**
- Modify: `app/domains/weekly_summaries/router.py`
- Modify: `app/domains/suggestions/service.py`
- Create: `backend/tests/test_goal_nudges.py`

- [x] **Step 1: Write failing test for goal nudge generation**

Create `backend/tests/test_goal_nudges.py`:

```python
from datetime import date, timedelta

import pytest

from app.domains.goals.models import Goal, GoalProgress
from app.domains.suggestions.models import Suggestion


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "nudge@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_completed_goal_triggers_activation_nudge(db, auth_and_user):
    _, user_id = auth_and_user
    completed = Goal(user_id=user_id, name="Ship MVP", category="projects", status="completed")
    inactive = Goal(user_id=user_id, name="Learn music", category="personal", status="inactive")
    db.add_all([completed, inactive])
    await db.flush()

    from app.domains.suggestions.service import generate_goal_nudges
    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn music" in n.body_text for n in nudges)


async def test_stale_goal_triggers_park_nudge(db, auth_and_user):
    _, user_id = auth_and_user
    stale = Goal(user_id=user_id, name="Learn driving", category="personal", status="active")
    db.add(stale)
    await db.flush()

    from app.domains.suggestions.service import generate_goal_nudges
    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn driving" in n.body_text for n in nudges)
```

- [x] **Step 2: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/test_goal_nudges.py -v`

Expected: FAIL — `generate_goal_nudges` not found

- [x] **Step 3: Add goal nudge generation to suggestions service**

In `app/domains/suggestions/service.py`, add:

```python
from datetime import timedelta

from app.domains.goals.models import Goal, GoalProgress


async def generate_goal_nudges(db: AsyncSession, user_id: str) -> list[Suggestion]:
    nudges: list[Suggestion] = []
    today = date.today()
    two_weeks_ago = today - timedelta(days=14)

    # Find completed active goals that might trigger activation nudges
    completed_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "completed")
    )
    inactive_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "inactive")
    )
    inactive_list = list(inactive_goals.scalars().all())

    if inactive_list:
        completed_list = list(completed_goals.scalars().all())
        for inactive in inactive_list:
            existing = await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id,
                    Suggestion.type == "goal_nudge",
                    Suggestion.goal_id == inactive.id,
                    Suggestion.status == "pending",
                )
            )
            if existing.scalar_one_or_none():
                continue

            body = f"Want to activate '{inactive.name}'?"
            if completed_list:
                body = f"You finished '{completed_list[0].name}' — want to activate '{inactive.name}'?"

            nudge = Suggestion(
                user_id=user_id,
                type="goal_nudge",
                body_text=body,
                parsed_data={"action": "activate", "target_goal_id": inactive.id},
                goal_id=inactive.id,
                status="pending",
            )
            db.add(nudge)
            nudges.append(nudge)
            break

    # Find stale active goals
    active_goals = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    for goal in active_goals.scalars().all():
        progress = await db.execute(
            select(GoalProgress).where(
                GoalProgress.goal_id == goal.id,
                GoalProgress.date >= two_weeks_ago,
            )
        )
        if not list(progress.scalars().all()):
            existing = await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id,
                    Suggestion.type == "goal_nudge",
                    Suggestion.goal_id == goal.id,
                    Suggestion.status == "pending",
                )
            )
            if existing.scalar_one_or_none():
                continue

            nudge = Suggestion(
                user_id=user_id,
                type="goal_nudge",
                body_text=f"Haven't seen activity on '{goal.name}' lately. Keep it active or park it?",
                parsed_data={"action": "park_or_keep", "target_goal_id": goal.id},
                goal_id=goal.id,
                status="pending",
            )
            db.add(nudge)
            nudges.append(nudge)

    await db.flush()
    logger.info("Generated %d goal nudges user=%s", len(nudges), user_id)
    return nudges
```

- [x] **Step 4: Add goal_nudge materializer**

In `app/domains/suggestions/service.py`, add the materializer function and register it in `MATERIALIZE_MAP`:

```python
def _materialize_goal_nudge(db: AsyncSession, user_id: str, suggestion: Suggestion):
    return None


MATERIALIZE_MAP["goal_nudge"] = ("goals", _materialize_goal_nudge)
```

The `goal_nudge` type uses custom actions (activate/deactivate) rather than standard materialization, so the materializer is a no-op. The actual status change happens through the goal status endpoint when the user clicks "Activate" or "Deactivate" in the bell.

- [x] **Step 5: Wire nudges into weekly summary generation**

In `app/domains/weekly_summaries/router.py`, add after the goal decomposition try/except block:

```python
    try:
        from app.domains.suggestions.service import generate_goal_nudges
        await generate_goal_nudges(db, current_user.id)
    except Exception:
        logger.exception("Goal nudge generation failed user=%s", current_user.id)
```

- [x] **Step 6: Run tests**

Run: `cd backend && python -m pytest tests/test_goal_nudges.py -v`

Expected: All 2 tests PASS

- [x] **Step 7: Run full suite**

Run: `cd backend && python -m pytest tests/ -x -q`

Expected: All tests pass

- [x] **Step 8: Commit**

```bash
git add backend/app/domains/suggestions/service.py backend/app/domains/weekly_summaries/router.py backend/tests/test_goal_nudges.py
git commit -m "feat: add goal nudge suggestions — activation and stale goal nudges during weekly summary"
```
