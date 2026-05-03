# Rail as AI Planning Brain — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform the `/tasks` companion rail from passive widgets into Jarvis's planning brain with deterministic insights, enhanced week planning, React Query caching, and full drag-and-drop scheduling.

**Architecture:** Backend gets a new insights service (`app/ai/insights.py`) and an enhanced week planner (`app/ai/week_planner.py`). Frontend adopts React Query project-wide as the shared data layer, with a `JarvisTasksRail` component replacing generic widgets on `/tasks`. `@dnd-kit/core` provides full-vocabulary drag-and-drop between the rail and day sections. A 15-line mini-store bridges the DnD context and task detail modal across sibling components.

**Tech Stack:** Python/FastAPI, SQLAlchemy, Pydantic (backend); React 19, TypeScript, Tailwind v4, `@tanstack/react-query`, `@dnd-kit/core`, `@dnd-kit/utilities` (frontend)

---

## File Map

### New files

| File | Responsibility |
|---|---|
| `backend/app/ai/insights.py` | `compute_insights()` — six deterministic insight computations |
| `backend/app/ai/week_planner.py` | `WeekPlanner.plan()` — replaces `week_arranger.py`, injects insights into LLM prompt |
| `backend/tests/domains/test_insights.py` | Tests for all six insight types |
| `backend/tests/domains/test_plan_week.py` | Tests for plan-week endpoint rename + insights injection |
| `frontend/src/lib/queryClient.ts` | React Query `QueryClient` singleton |
| `frontend/src/components/JarvisTasksRail.tsx` | State A (idle) + State B (suggestions) rail component |
| `frontend/src/components/DraggableTaskChip.tsx` | Shared draggable chip for backlog + suggestions |
| `frontend/src/stores/tasksPageStore.ts` | Mini-store for `onDragEnd` + `openTaskDetail` refs |
| `frontend/src/hooks/useInsights.ts` | `useQuery` wrapper for `GET /api/tasks/insights` |
| `frontend/src/hooks/usePlanWeek.ts` | `useMutation` for `POST /api/tasks/plan-week` |
| `frontend/src/hooks/useScheduleTask.ts` | `useMutation` with optimistic cache update |

### Modified files

| File | Changes |
|---|---|
| `backend/app/ai/schemas.py` | Add `WeekPlanResult` with `week_summary`, keep `ArrangementItem` |
| `backend/app/domains/tasks/router.py` | Rename `arrange-week` → `plan-week`, add `GET /insights`, import `WeekPlanner` + `compute_insights` |
| `backend/app/domains/tasks/schemas.py` | Add `InsightResponse`, `PlanWeekResponse` |
| `frontend/package.json` | Add `@tanstack/react-query`, `@dnd-kit/core`, `@dnd-kit/utilities` |
| `frontend/src/App.tsx` | Wrap with `<QueryClientProvider>` |
| `frontend/src/hooks/useBacklog.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useWeekTasks.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useSettings.ts` | Rewrite to `useQuery` + `useMutation` |
| `frontend/src/hooks/useNarration.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useEntryDates.ts` | Rewrite to `useQuery` |
| `frontend/src/hooks/useSuggestions.ts` | Rewrite to `useQuery` + `useMutation` |
| `frontend/src/api/tasks.ts` | Add `planWeek()`, `getInsights()`, `unscheduleTask()` |
| `frontend/src/types/api.ts` | Add `TaskInsight`, `PlanWeekResponse` |
| `frontend/src/components/AppShell.tsx` | Wrap content in `<DndContext>` + `<DragOverlay>` |
| `frontend/src/components/CompanionRail.tsx` | Branch `pageId === "tasks"` for `<JarvisTasksRail />` |
| `frontend/src/components/DaySection.tsx` | Add `useDroppable`, remove ghost props/rendering |
| `frontend/src/components/TaskCard.tsx` | Add `useDraggable` |
| `frontend/src/pages/Tasks.tsx` | Remove ghost state, register mini-store, add `handleDragEnd` |
| `frontend/src/lib/pages.ts` | Clear tasks page `defaultRailWidgets` |

### Deleted files

| File | Reason |
|---|---|
| `backend/app/ai/week_arranger.py` | Renamed to `week_planner.py` |

---

## Task 1: Backend — Insights Service

**Files:**
- Create: `backend/app/ai/insights.py`
- Create: `backend/tests/domains/test_insights.py`
- Modify: `backend/app/domains/tasks/schemas.py`
- Modify: `backend/app/domains/tasks/router.py`

- [ ] **Step 1: Write the Pydantic schema for insights**

In `backend/app/domains/tasks/schemas.py`, add at the end of the file:

```python
class InsightResponse(BaseModel):
    type: str
    severity: str
    message: str
    detail: str | None = None
    task_id: str | None = None
    date: str | None = None
```

- [ ] **Step 2: Write the failing test for `compute_insights`**

Create `backend/tests/domains/test_insights.py`:

```python
from datetime import date, timedelta

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "insight@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _create_task(client, headers, **overrides):
    payload = {"title": "Test task", **overrides}
    res = await client.post("/api/tasks", headers=headers, json=payload)
    assert res.status_code == 200
    return res.json()


async def test_deferral_streak_insight(client, auth_headers):
    today = str(date.today())
    task = await _create_task(client, auth_headers, title="Call dentist", scheduled_date=today)
    tid = task["id"]
    # Defer 4 times
    for _ in range(4):
        await client.post(f"/api/tasks/{tid}/defer", headers=auth_headers)

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    deferral = [i for i in insights if i["type"] == "deferral_streak"]
    assert len(deferral) >= 1
    assert deferral[0]["severity"] == "critical"
    assert deferral[0]["task_id"] == tid


async def test_overdue_pressure_insight(client, auth_headers):
    yesterday = str(date.today() - timedelta(days=1))
    today = str(date.today())
    await _create_task(client, auth_headers, title="Overdue 1", scheduled_date=yesterday)
    await _create_task(client, auth_headers, title="Overdue 2", scheduled_date=yesterday)
    await _create_task(client, auth_headers, title="Overdue 3", scheduled_date=yesterday)

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    overdue = [i for i in insights if i["type"] == "overdue_pressure"]
    assert len(overdue) == 1
    assert overdue[0]["severity"] == "critical"


async def test_capacity_warning_insight(client, auth_headers):
    today = str(date.today())
    # 4 tasks at 120 min = 480 min > 360 min threshold
    for i in range(4):
        await _create_task(
            client, auth_headers,
            title=f"Big task {i}",
            scheduled_date=today,
            estimated_minutes=120,
        )

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    capacity = [i for i in insights if i["type"] == "capacity_warning"]
    assert len(capacity) >= 1
    assert capacity[0]["severity"] == "critical"  # 480 > 360


async def test_goal_neglect_insight(client, auth_headers, db):
    today = str(date.today())
    # Create a goal directly via API
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Get fit", "category": "fitness"},
    )
    assert goal_res.status_code == 200

    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    insights = res.json()
    neglect = [i for i in insights if i["type"] == "goal_neglect"]
    assert len(neglect) >= 1
    assert "Get fit" in neglect[0]["message"]


async def test_empty_backlog_returns_no_insights(client, auth_headers):
    today = str(date.today())
    res = await client.get(f"/api/tasks/insights?week_start={today}", headers=auth_headers)
    assert res.status_code == 200
    assert res.json() == []
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_insights.py -v`
Expected: FAIL — 404 on `/api/tasks/insights`

- [ ] **Step 4: Implement `compute_insights`**

Create `backend/app/ai/insights.py`:

```python
import logging
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal
from app.domains.tasks.events_models import TaskEvent
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import InsightResponse

logger = logging.getLogger(__name__)


async def compute_insights(
    user_id: str,
    week_start: date,
    db: AsyncSession,
) -> list[InsightResponse]:
    insights: list[InsightResponse] = []
    today = date.today()
    week_end = week_start + timedelta(days=7)

    # 1. Deferral streaks
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.deferred_count >= 2,
            Task.status.notin_(["done", "skipped"]),
        )
    )
    for task in result.scalars().all():
        severity = "critical" if task.deferred_count >= 4 else "warning"
        insights.append(InsightResponse(
            type="deferral_streak",
            severity=severity,
            message=f'"{task.title}" deferred {task.deferred_count} times',
            detail=f"Due {task.due_date}" if task.due_date else None,
            task_id=task.id,
        ))

    # 2. Overdue pressure
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.status == "scheduled",
            Task.scheduled_date < today,
        )
    )
    overdue_tasks = list(result.scalars().all())
    if overdue_tasks:
        oldest_days = max((today - t.scheduled_date).days for t in overdue_tasks)
        severity = "critical" if len(overdue_tasks) >= 3 else "warning"
        insights.append(InsightResponse(
            type="overdue_pressure",
            severity=severity,
            message=f"{len(overdue_tasks)} task{'s' if len(overdue_tasks) != 1 else ''} overdue",
            detail=f"Oldest is {oldest_days} day{'s' if oldest_days != 1 else ''} late",
        ))

    # 3. Effort imbalance — flag days where >80% tasks share an effort_category
    result = await db.execute(
        select(Task).where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
            Task.effort_category.isnot(None),
        )
    )
    by_day: dict[date, list[str]] = defaultdict(list)
    for task in result.scalars().all():
        if task.scheduled_date and task.effort_category:
            by_day[task.scheduled_date].append(task.effort_category)

    for day, categories in by_day.items():
        if len(categories) < 2:
            continue
        counts = defaultdict(int)
        for c in categories:
            counts[c] += 1
        dominant = max(counts, key=counts.get)  # type: ignore[arg-type]
        if counts[dominant] / len(categories) > 0.8:
            day_name = day.strftime("%A")
            insights.append(InsightResponse(
                type="effort_imbalance",
                severity="warning",
                message=f"{day_name} is {counts[dominant]}/{len(categories)} {dominant}",
                detail="Consider mixing effort types",
                date=str(day),
            ))

    # 4. Goal neglect — active goals with no tasks scheduled this week
    goals_result = await db.execute(
        select(Goal).where(Goal.user_id == user_id, Goal.status == "active")
    )
    active_goals = list(goals_result.scalars().all())
    if active_goals:
        tasks_result = await db.execute(
            select(Task.goal_id).where(
                Task.user_id == user_id,
                Task.scheduled_date >= week_start,
                Task.scheduled_date < week_end,
                Task.goal_id.isnot(None),
            ).distinct()
        )
        covered_goal_ids = {row[0] for row in tasks_result.all()}
        for goal in active_goals:
            if goal.id not in covered_goal_ids:
                insights.append(InsightResponse(
                    type="goal_neglect",
                    severity="info",
                    message=f'No tasks for "{goal.name}" this week',
                ))

    # 5. Capacity warning — days exceeding 6h (360 min)
    result = await db.execute(
        select(
            Task.scheduled_date,
            func.sum(Task.estimated_minutes),
        )
        .where(
            Task.user_id == user_id,
            Task.scheduled_date >= week_start,
            Task.scheduled_date < week_end,
            Task.estimated_minutes.isnot(None),
        )
        .group_by(Task.scheduled_date)
    )
    for row in result.all():
        sched_date, total_min = row
        if total_min and total_min > 360:
            severity = "critical" if total_min > 480 else "warning"
            day_name = sched_date.strftime("%A")
            hours = round(total_min / 60, 1)
            insights.append(InsightResponse(
                type="capacity_warning",
                severity=severity,
                message=f"{day_name} has {hours}h of task time",
                detail="Near capacity" if total_min <= 480 else "Over capacity",
                date=str(sched_date),
            ))

    # 6. Completion velocity — done vs scheduled in last 7 days
    seven_days_ago = today - timedelta(days=7)
    done_result = await db.execute(
        select(func.count()).select_from(TaskEvent).where(
            TaskEvent.user_id == user_id,
            TaskEvent.to_status == "done",
            TaskEvent.created_at >= seven_days_ago,
        )
    )
    done_count = done_result.scalar() or 0

    scheduled_result = await db.execute(
        select(func.count()).select_from(Task).where(
            Task.user_id == user_id,
            Task.scheduled_date >= seven_days_ago,
            Task.scheduled_date < today,
        )
    )
    scheduled_count = scheduled_result.scalar() or 0

    if scheduled_count > 0:
        ratio = done_count / scheduled_count
        severity = "warning" if ratio < 0.3 else "info"
        insights.append(InsightResponse(
            type="completion_velocity",
            severity=severity,
            message=f"Completed {done_count} of {scheduled_count} last 7 days",
            detail=f"{round(ratio * 100)}% completion rate",
        ))

    logger.info("Computed insights user=%s count=%d", user_id, len(insights))
    return insights
```

- [ ] **Step 5: Add the `/insights` endpoint to the router**

In `backend/app/domains/tasks/router.py`, add this import at the top:

```python
from app.ai.insights import compute_insights
```

Then add this route after the `/backlog` route (after line 77):

```python
@router.get("/insights", response_model=list[InsightResponse])
async def insights_route(
    week_start: DateType = Query(..., alias="week_start"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await compute_insights(current_user.id, week_start, db)
```

Also add `InsightResponse` to the import from schemas (line 17-28):

```python
from app.domains.tasks.schemas import (
    ArrangeWeekResponse,
    DeferRequest,
    InsightResponse,
    ParsedTaskResponse,
    ...
)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/domains/test_insights.py -v`
Expected: All 5 tests PASS

- [ ] **Step 7: Run full backend test suite**

Run: `cd backend && python -m pytest -v`
Expected: All existing tests still pass

- [ ] **Step 8: Commit**

```bash
git add backend/app/ai/insights.py backend/tests/domains/test_insights.py backend/app/domains/tasks/schemas.py backend/app/domains/tasks/router.py
git commit -m "feat: add deterministic insights service with six insight types"
```

---

## Task 2: Backend — Rename arrange-week to plan-week with insights injection

**Files:**
- Create: `backend/app/ai/week_planner.py`
- Create: `backend/tests/domains/test_plan_week.py`
- Delete: `backend/app/ai/week_arranger.py`
- Modify: `backend/app/ai/schemas.py`
- Modify: `backend/app/domains/tasks/router.py`

- [ ] **Step 1: Add `WeekPlanResult` to schemas**

In `backend/app/ai/schemas.py`, replace the last two classes (lines 131-139):

```python
class ArrangementItem(BaseModel):
    task_id: str
    suggested_date: str
    suggested_time: str | None = None
    reasoning: str


class WeekPlanResult(BaseModel):
    week_summary: str = ""
    arrangements: list[ArrangementItem] = []
```

- [ ] **Step 2: Add `PlanWeekResponse` to task schemas**

In `backend/app/domains/tasks/schemas.py`, replace `ArrangeWeekResponse` (line 106-107):

```python
class PlanWeekResponse(BaseModel):
    week_summary: str
    arrangements: list[dict]
```

- [ ] **Step 3: Write the failing test**

Create `backend/tests/domains/test_plan_week.py`:

```python
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "plan@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_plan_week_endpoint_exists(client, auth_headers):
    today = str(date.today())
    mock_result = {
        "week_summary": "Front-loaded deadlines.",
        "arrangements": [
            {
                "task_id": "fake-id",
                "suggested_date": today,
                "suggested_time": "09:00",
                "reasoning": "overdue",
            }
        ],
    }
    with patch("app.domains.tasks.router.WeekPlanner") as MockPlanner:
        instance = MockPlanner.return_value
        instance.plan = AsyncMock(return_value=mock_result)

        # Create a backlog task first so the endpoint has data
        await client.post(
            "/api/tasks", headers=auth_headers, json={"title": "Test task"}
        )
        res = await client.post(
            f"/api/tasks/plan-week?date={today}", headers=auth_headers
        )
        assert res.status_code == 200
        body = res.json()
        assert "week_summary" in body
        assert "arrangements" in body
        assert body["week_summary"] == "Front-loaded deadlines."


async def test_old_arrange_week_endpoint_removed(client, auth_headers):
    today = str(date.today())
    res = await client.post(
        f"/api/tasks/arrange-week?date={today}", headers=auth_headers
    )
    assert res.status_code in (404, 405)
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `cd backend && python -m pytest tests/domains/test_plan_week.py -v`
Expected: FAIL — endpoint doesn't exist yet

- [ ] **Step 5: Create `week_planner.py`**

Create `backend/app/ai/week_planner.py`:

```python
import json
import logging

from app.ai.llm import LiteLLMClient
from app.domains.tasks.schemas import InsightResponse

logger = logging.getLogger(__name__)

PLAN_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Distribute the user's backlog tasks across the coming week.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    "- High-priority tasks (1-2) earlier in the week\n"
    "- Spread effort categories across days — don't cluster all 'admin' or 'deep_work' on one day\n"
    "- Respect estimated_minutes — don't overload a day beyond ~6 hours of task time\n"
    "- Leave Sat/Sun lighter unless the user has weekend-appropriate tasks\n"
    "- Mix effort levels within each day — pair a heavy task with light ones\n"
    "- Factor in the insights provided — they highlight patterns the user may not notice\n\n"
    "Return JSON: {week_summary: \"one paragraph explaining your approach\", "
    "arrangements: [{task_id, suggested_date (YYYY-MM-DD), "
    "suggested_time (HH:MM or null), reasoning}]}\n"
    "Only include tasks you are scheduling. Skip tasks that are better left in the backlog."
)


def _format_insights(insights: list[InsightResponse]) -> str:
    if not insights:
        return "No notable patterns this week."
    lines = []
    for i in insights:
        line = f"- [{i.severity}] {i.message}"
        if i.detail:
            line += f" ({i.detail})"
        lines.append(line)
    return "\n".join(lines)


class WeekPlanner:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def plan(
        self,
        backlog_tasks: list[dict],
        already_scheduled: list[dict],
        week_start: str,
        insights: list[InsightResponse],
        calendar_events: list[dict] | None = None,
    ) -> dict:
        if not backlog_tasks:
            return {"week_summary": "No backlog tasks to schedule.", "arrangements": []}

        backlog_block = json.dumps(backlog_tasks, indent=2)
        scheduled_block = (
            json.dumps(already_scheduled, indent=2)
            if already_scheduled
            else "Nothing scheduled yet."
        )
        calendar_block = (
            json.dumps(calendar_events, indent=2)
            if calendar_events
            else "No calendar data available."
        )
        insights_block = _format_insights(insights)

        user_msg = (
            f"Week starting: {week_start}\n\n"
            f"Calendar blocks this week:\n{calendar_block}\n\n"
            f"Insights about this user's week:\n{insights_block}\n\n"
            f"Factor these into your scheduling decisions.\n\n"
            f"Backlog tasks to schedule:\n{backlog_block}\n\n"
            f"Already scheduled this week:\n{scheduled_block}"
        )

        logger.info("Week plan starting backlog=%d insights=%d", len(backlog_tasks), len(insights))
        from app.ai.schemas import WeekPlanResult

        result = await self.llm.complete(
            user_msg, response_model=WeekPlanResult, system_prompt=PLAN_SYSTEM
        )
        logger.info(
            "Week plan complete arrangements=%d summary_len=%d",
            len(result.arrangements),
            len(result.week_summary),
        )
        return {
            "week_summary": result.week_summary,
            "arrangements": [a.model_dump() for a in result.arrangements],
        }
```

- [ ] **Step 6: Update the router — replace arrange-week with plan-week**

In `backend/app/domains/tasks/router.py`, replace the imports and route:

Replace the `week_arranger` import (line 10):
```python
from app.ai.week_planner import WeekPlanner
```

Replace the `ArrangeWeekResponse` import in the schemas block with `PlanWeekResponse`.

Replace the `arrange_week_route` function (lines 100-136):
```python
@router.post("/plan-week", response_model=PlanWeekResponse)
async def plan_week_route(
    date: DateType = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    llm = LiteLLMClient(model=settings.extraction_model, api_key=settings.llm_api_key)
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
```

- [ ] **Step 7: Delete old `week_arranger.py`**

```bash
rm backend/app/ai/week_arranger.py
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `cd backend && python -m pytest tests/domains/test_plan_week.py -v`
Expected: Both tests PASS

- [ ] **Step 9: Run full backend test suite**

Run: `cd backend && python -m pytest -v`
Expected: All tests pass (no other code imports `week_arranger` directly)

- [ ] **Step 10: Commit**

```bash
git add backend/app/ai/week_planner.py backend/app/ai/schemas.py backend/app/domains/tasks/router.py backend/app/domains/tasks/schemas.py backend/tests/domains/test_plan_week.py
git rm backend/app/ai/week_arranger.py
git commit -m "feat: rename arrange-week to plan-week, inject insights into LLM prompt"
```

---

## Task 3: Frontend — Install dependencies and set up React Query

**Files:**
- Modify: `frontend/package.json`
- Create: `frontend/src/lib/queryClient.ts`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Install dependencies**

```bash
cd frontend && npm install @tanstack/react-query @dnd-kit/core @dnd-kit/utilities
```

- [ ] **Step 2: Create QueryClient singleton**

Create `frontend/src/lib/queryClient.ts`:

```ts
import { QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30 * 1000,
      retry: 1,
    },
  },
});
```

- [ ] **Step 3: Wrap App with QueryClientProvider**

In `frontend/src/App.tsx`, add imports and wrap the router:

```tsx
import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { useAuth } from "./hooks/useAuth";
import { queryClient } from "./lib/queryClient";
import { Goals } from "./pages/Goals";
import { Journal } from "./pages/Journal";
import { Login } from "./pages/Login";
import { Progress } from "./pages/Progress";
import { Register } from "./pages/Register";
import { Today } from "./pages/Today";
import Tasks from "./pages/Tasks";
import { WeeklySummary } from "./pages/WeeklySummary";

function App() {
  const { user, loading, login, register, logout } = useAuth();

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route
            path="/login"
            element={user ? <Navigate to="/" replace /> : <Login onLogin={login} />}
          />
          <Route
            path="/register"
            element={user ? <Navigate to="/" replace /> : <Register onRegister={register} />}
          />
          <Route
            element={
              <ProtectedRoute user={user} loading={loading}>
                <AppShell userName={user?.name ?? ""} onLogout={logout} />
              </ProtectedRoute>
            }
          >
            <Route path="/" element={<Today />} />
            <Route path="/journal" element={<Journal />} />
            <Route path="/goals" element={<Goals />} />
            <Route path="/progress" element={<Progress />} />
            <Route path="/weekly-summary" element={<WeeklySummary />} />
            <Route path="/tasks" element={<Tasks />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
```

- [ ] **Step 4: Verify the app compiles**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 5: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/lib/queryClient.ts frontend/src/App.tsx
git commit -m "feat: install react-query and dnd-kit, add QueryClientProvider"
```

---

## Task 4: Frontend — Migrate existing hooks to React Query

**Files:**
- Modify: `frontend/src/hooks/useBacklog.ts`
- Modify: `frontend/src/hooks/useWeekTasks.ts`
- Modify: `frontend/src/hooks/useSettings.ts`
- Modify: `frontend/src/hooks/useNarration.ts`
- Modify: `frontend/src/hooks/useEntryDates.ts`
- Modify: `frontend/src/hooks/useSuggestions.ts`

- [ ] **Step 1: Migrate `useBacklog`**

Rewrite `frontend/src/hooks/useBacklog.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { listBacklog } from "../api/tasks";

export function useBacklog() {
  const { data: tasks = [], isLoading: loading, refetch } = useQuery({
    queryKey: ["backlog"],
    queryFn: listBacklog,
  });

  return { tasks, loading, refresh: refetch };
}
```

- [ ] **Step 2: Migrate `useWeekTasks`**

Rewrite `frontend/src/hooks/useWeekTasks.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { listWeekTasks } from "../api/tasks";

export function useWeekTasks(weekStart: string) {
  const { data: tasks = [], isLoading: loading, refetch } = useQuery({
    queryKey: ["weekTasks", weekStart],
    queryFn: () => listWeekTasks(weekStart),
  });

  return { tasks, loading, refresh: refetch };
}
```

- [ ] **Step 3: Migrate `useSettings`**

Rewrite `frontend/src/hooks/useSettings.ts`:

```ts
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSettings, updateSettings } from "../api/settings";
import type { UserSettingsUpdate } from "../types/api";

export function useSettings() {
  const queryClient = useQueryClient();

  const { data: settings = null, isLoading: loading } = useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
  });

  const mutation = useMutation({
    mutationFn: (data: UserSettingsUpdate) => updateSettings(data),
    onSuccess: (updated) => {
      queryClient.setQueryData(["settings"], updated);
    },
  });

  return { settings, loading, update: mutation.mutateAsync };
}
```

- [ ] **Step 4: Migrate `useNarration`**

Rewrite `frontend/src/hooks/useNarration.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { getTodayNarration } from "../api/narration";

export function useNarration() {
  const { data: narration = null, isLoading: loading, isError: error } = useQuery({
    queryKey: ["narration"],
    queryFn: getTodayNarration,
    staleTime: 5 * 60 * 1000,
  });

  return { narration, loading, error };
}
```

- [ ] **Step 5: Migrate `useEntryDates`**

Rewrite `frontend/src/hooks/useEntryDates.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { listEntryDates } from "../api/journal";

export function useEntryDates(from: string, to: string) {
  const { data: entryDates = new Set<string>(), isLoading: loading } = useQuery({
    queryKey: ["entryDates", from, to],
    queryFn: async () => {
      const dates = await listEntryDates(from, to);
      return new Set(dates);
    },
  });

  return { entryDates, loading };
}
```

- [ ] **Step 6: Migrate `useSuggestions`**

Rewrite `frontend/src/hooks/useSuggestions.ts`:

```ts
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
  getCount,
  listPending,
} from "../api/suggestions";

export function useSuggestions() {
  const queryClient = useQueryClient();

  const { data: suggestions = [], isLoading: loading } = useQuery({
    queryKey: ["suggestions"],
    queryFn: listPending,
  });

  const { data: count = 0 } = useQuery({
    queryKey: ["suggestionsCount"],
    queryFn: getCount,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["suggestions"] });
    queryClient.invalidateQueries({ queryKey: ["suggestionsCount"] });
  };

  const approveMut = useMutation({
    mutationFn: approveSuggestion,
    onSuccess: invalidate,
  });

  const dismissMut = useMutation({
    mutationFn: dismissSuggestion,
    onSuccess: invalidate,
  });

  const editMut = useMutation({
    mutationFn: ({ id, bodyText }: { id: string; bodyText: string }) =>
      editSuggestion(id, bodyText),
    onSuccess: invalidate,
  });

  return {
    suggestions,
    count,
    loading,
    approve: approveMut.mutateAsync,
    dismiss: dismissMut.mutateAsync,
    edit: (id: string, bodyText: string) => editMut.mutateAsync({ id, bodyText }),
    refresh: invalidate,
  };
}
```

- [ ] **Step 7: Verify the app compiles**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 8: Run frontend tests**

```bash
cd frontend && npx vitest run
```
Expected: Existing tests pass (may need `QueryClientProvider` wrapper in test setup if tests render hooks)

- [ ] **Step 9: Commit**

```bash
git add frontend/src/hooks/useBacklog.ts frontend/src/hooks/useWeekTasks.ts frontend/src/hooks/useSettings.ts frontend/src/hooks/useNarration.ts frontend/src/hooks/useEntryDates.ts frontend/src/hooks/useSuggestions.ts
git commit -m "refactor: migrate all fetch hooks to React Query"
```

---

## Task 5: Frontend — API functions and types for insights + plan-week

**Files:**
- Modify: `frontend/src/types/api.ts`
- Modify: `frontend/src/api/tasks.ts`
- Create: `frontend/src/hooks/useInsights.ts`
- Create: `frontend/src/hooks/usePlanWeek.ts`
- Create: `frontend/src/hooks/useScheduleTask.ts`

- [ ] **Step 1: Add types**

In `frontend/src/types/api.ts`, add after the `ArrangeWeekResponse` interface (replace it):

```ts
export interface TaskInsight {
  type: string;
  severity: string;
  message: string;
  detail: string | null;
  task_id: string | null;
  date: string | null;
}

export interface PlanWeekResponse {
  week_summary: string;
  arrangements: ArrangementItem[];
}
```

Remove the old `ArrangeWeekResponse` interface.

- [ ] **Step 2: Update API functions**

In `frontend/src/api/tasks.ts`, replace the `arrangeWeek` function and add new ones:

```ts
import type { PlanWeekResponse, ParsedTask, Task, TaskCreate, TaskEvent, TaskInsight } from "../types/api";
```

Remove the `arrangeWeek` function. Add:

```ts
export async function planWeek(date: string): Promise<PlanWeekResponse> {
  const res = await api.post<PlanWeekResponse>("/tasks/plan-week", null, {
    params: { date },
  });
  return res.data;
}

export async function getInsights(weekStart: string): Promise<TaskInsight[]> {
  const res = await api.get<TaskInsight[]>("/tasks/insights", {
    params: { week_start: weekStart },
  });
  return res.data;
}

export async function unscheduleTask(id: string): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}`, {
    scheduled_date: null,
    scheduled_time: null,
    status: "confirmed",
  });
  return res.data;
}
```

- [ ] **Step 3: Create `useInsights` hook**

Create `frontend/src/hooks/useInsights.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { getInsights } from "../api/tasks";

export function useInsights(weekStart: string) {
  const { data: insights = [], isLoading: loading } = useQuery({
    queryKey: ["insights", weekStart],
    queryFn: () => getInsights(weekStart),
    staleTime: 5 * 60 * 1000,
  });

  return { insights, loading };
}
```

- [ ] **Step 4: Create `usePlanWeek` hook**

Create `frontend/src/hooks/usePlanWeek.ts`:

```ts
import { useMutation } from "@tanstack/react-query";
import { planWeek } from "../api/tasks";

export function usePlanWeek() {
  return useMutation({
    mutationFn: (weekStart: string) => planWeek(weekStart),
  });
}
```

- [ ] **Step 5: Create `useScheduleTask` hook with optimistic updates**

Create `frontend/src/hooks/useScheduleTask.ts`:

```ts
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { scheduleTask, unscheduleTask } from "../api/tasks";
import type { Task } from "../types/api";

interface ScheduleVars {
  task: Task;
  date: string;
  time?: string;
}

interface UnscheduleVars {
  task: Task;
}

export function useScheduleTask(weekStart: string) {
  const queryClient = useQueryClient();

  const schedule = useMutation({
    mutationFn: ({ task, date, time }: ScheduleVars) =>
      scheduleTask(task.id, date, time),

    onMutate: async ({ task, date }) => {
      await queryClient.cancelQueries({ queryKey: ["backlog"] });
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevBacklog = queryClient.getQueryData<Task[]>(["backlog"]);
      const prevWeek = queryClient.getQueryData<Task[]>(["weekTasks", weekStart]);

      queryClient.setQueryData<Task[]>(["backlog"], (old = []) =>
        old.filter((t) => t.id !== task.id)
      );
      queryClient.setQueryData<Task[]>(["weekTasks", weekStart], (old = []) => [
        ...old.filter((t) => t.id !== task.id),
        { ...task, scheduled_date: date, status: "scheduled" },
      ]);

      return { prevBacklog, prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevBacklog) {
        queryClient.setQueryData(["backlog"], context.prevBacklog);
      }
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  const unschedule = useMutation({
    mutationFn: ({ task }: UnscheduleVars) => unscheduleTask(task.id),

    onMutate: async ({ task }) => {
      await queryClient.cancelQueries({ queryKey: ["backlog"] });
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevBacklog = queryClient.getQueryData<Task[]>(["backlog"]);
      const prevWeek = queryClient.getQueryData<Task[]>(["weekTasks", weekStart]);

      queryClient.setQueryData<Task[]>(["weekTasks", weekStart], (old = []) =>
        old.filter((t) => t.id !== task.id)
      );
      queryClient.setQueryData<Task[]>(["backlog"], (old = []) => [
        ...old,
        { ...task, scheduled_date: null, scheduled_time: null, status: "confirmed" },
      ]);

      return { prevBacklog, prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevBacklog) {
        queryClient.setQueryData(["backlog"], context.prevBacklog);
      }
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  const reschedule = useMutation({
    mutationFn: ({ task, date, time }: ScheduleVars) =>
      scheduleTask(task.id, date, time),

    onMutate: async ({ task, date }) => {
      await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

      const prevWeek = queryClient.getQueryData<Task[]>(["weekTasks", weekStart]);

      queryClient.setQueryData<Task[]>(["weekTasks", weekStart], (old = []) =>
        old.map((t) =>
          t.id === task.id ? { ...t, scheduled_date: date } : t
        )
      );

      return { prevWeek };
    },

    onError: (_err, _vars, context) => {
      if (context?.prevWeek) {
        queryClient.setQueryData(["weekTasks", weekStart], context.prevWeek);
      }
    },
  });

  return {
    schedule: schedule.mutate,
    scheduleAsync: schedule.mutateAsync,
    unschedule: unschedule.mutate,
    reschedule: reschedule.mutate,
    isScheduling: schedule.isPending || unschedule.isPending || reschedule.isPending,
  };
}
```

- [ ] **Step 6: Verify compilation**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 7: Commit**

```bash
git add frontend/src/types/api.ts frontend/src/api/tasks.ts frontend/src/hooks/useInsights.ts frontend/src/hooks/usePlanWeek.ts frontend/src/hooks/useScheduleTask.ts
git commit -m "feat: add insights/plan-week API functions and React Query hooks with optimistic updates"
```

---

## Task 6: Frontend — Mini-store and DraggableTaskChip

**Files:**
- Create: `frontend/src/stores/tasksPageStore.ts`
- Create: `frontend/src/components/DraggableTaskChip.tsx`

- [ ] **Step 1: Create the mini-store**

Create `frontend/src/stores/tasksPageStore.ts`:

```ts
import { useSyncExternalStore } from "react";
import type { DragEndEvent } from "@dnd-kit/core";
import type { Task } from "../types/api";

interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
}

let state: TasksPageState = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null };
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export const tasksPageStore = {
  register(handlers: Partial<TasksPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() {
    state = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null };
    emit();
  },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

export function useTasksPageStore() {
  return useSyncExternalStore(tasksPageStore.subscribe, tasksPageStore.getSnapshot);
}
```

- [ ] **Step 2: Create `DraggableTaskChip`**

Create `frontend/src/components/DraggableTaskChip.tsx`:

```tsx
import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import type { Task } from "../types/api";

interface Props {
  task: Task;
  dragId: string;
  dragData: Record<string, unknown>;
  suggestedTime?: string | null;
  reasoning?: string | null;
  overdueDays?: number | null;
  onAccept?: () => void;
  onClick: () => void;
}

export function DraggableTaskChip({
  task,
  dragId,
  dragData,
  suggestedTime,
  reasoning,
  overdueDays,
  onAccept,
  onClick,
}: Props) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: dragId,
    data: dragData,
  });

  const style = transform
    ? { transform: CSS.Translate.toString(transform), opacity: isDragging ? 0.5 : 1 }
    : undefined;

  const isOverdue = overdueDays != null && overdueDays > 0;
  const isSuggestion = reasoning != null;

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      className={`bg-[#211d18] border rounded cursor-grab active:cursor-grabbing transition-colors ${
        isSuggestion
          ? "border-[#c9a87c40] border-l-2 border-l-accent-gold"
          : isOverdue
            ? "border-border-default border-l-2 border-l-accent-red"
            : "border-border-default"
      } ${isDragging ? "opacity-50" : ""}`}
    >
      <div className="p-2 flex items-start gap-2" onClick={onClick}>
        <div className="flex-1 min-w-0">
          <div className="flex justify-between items-center">
            <span className="text-[11px] text-text-primary truncate">{task.title}</span>
            {suggestedTime && (
              <span className="text-[10px] text-accent-gold shrink-0 ml-2">
                {suggestedTime.slice(0, 5)}
              </span>
            )}
          </div>
          {reasoning && (
            <p className="text-[10px] text-text-dim italic mt-0.5 line-clamp-2">
              &ldquo;{reasoning}&rdquo;
            </p>
          )}
          {!isSuggestion && (
            <div className="flex gap-1.5 mt-0.5">
              {isOverdue && (
                <span className="text-[9px] text-accent-red">{overdueDays}d late</span>
              )}
              {!isOverdue && (
                <span className="text-[9px] text-text-dim">P{task.priority}</span>
              )}
              {task.effort_category && (
                <span className="text-[9px] text-text-dim">&middot; {task.effort_category}</span>
              )}
            </div>
          )}
        </div>
        {onAccept && (
          <button
            onClick={(e) => {
              e.stopPropagation();
              onAccept();
            }}
            className="shrink-0 w-6 h-6 rounded bg-accent-gold text-white text-[11px] flex items-center justify-center hover:bg-accent-gold/80"
          >
            &#10003;
          </button>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Verify compilation**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 4: Commit**

```bash
git add frontend/src/stores/tasksPageStore.ts frontend/src/components/DraggableTaskChip.tsx
git commit -m "feat: add tasks page mini-store and DraggableTaskChip component"
```

---

## Task 7: Frontend — JarvisTasksRail component

**Files:**
- Create: `frontend/src/components/JarvisTasksRail.tsx`

- [ ] **Step 1: Create the rail component**

Create `frontend/src/components/JarvisTasksRail.tsx`:

```tsx
import { useDroppable } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useBacklog } from "../hooks/useBacklog";
import { useInsights } from "../hooks/useInsights";
import { usePlanWeek } from "../hooks/usePlanWeek";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { ArrangementItem, Task } from "../types/api";
import { DraggableTaskChip } from "./DraggableTaskChip";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

const SEVERITY_DOT: Record<string, string> = {
  critical: "text-accent-red",
  warning: "text-accent-gold",
  info: "text-text-dim",
};

export function JarvisTasksRail() {
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const today = formatLocalDate(new Date());

  const { tasks: backlog } = useBacklog();
  const { insights } = useInsights(weekStart);
  const planWeek = usePlanWeek();
  const { schedule } = useScheduleTask(weekStart);
  const { openTaskDetail } = useTasksPageStore();

  const [suggestions, setSuggestions] = useState<ArrangementItem[]>([]);
  const [weekSummary, setWeekSummary] = useState<string | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [acceptProgress, setAcceptProgress] = useState<string | null>(null);

  const removeSuggestion = useCallback((taskId: string) => {
    setSuggestions((prev) => prev.filter((s) => s.task_id !== taskId));
  }, []);

  useEffect(() => {
    tasksPageStore.register({ removeSuggestion });
    return () => tasksPageStore.register({ removeSuggestion: null });
  }, [removeSuggestion]);

  const { setNodeRef: setBacklogDropRef, isOver: isBacklogOver } = useDroppable({
    id: "rail-backlog",
    data: { zone: "backlog" },
  });

  const overdueTasks = useMemo(() => {
    return backlog
      .filter((t) => t.status === "scheduled" && t.scheduled_date && t.scheduled_date < today)
      .map((t) => ({
        task: t,
        overdueDays: Math.floor(
          (new Date().getTime() - new Date(t.scheduled_date + "T00:00:00").getTime()) /
            (1000 * 60 * 60 * 24)
        ),
      }));
  }, [backlog, today]);

  const unscheduledTasks = useMemo(
    () => backlog.filter((t) => t.status === "confirmed"),
    [backlog]
  );

  async function handlePlanWeek() {
    setSuggesting(true);
    try {
      const result = await planWeek.mutateAsync(weekStart);
      const filtered = result.arrangements.filter((a) => a.suggested_date >= today);
      if (filtered.length === 0) {
        setSuggestions([]);
        setWeekSummary(null);
        return;
      }
      setSuggestions(filtered);
      setWeekSummary(result.week_summary);
    } catch {
      // Error shown inline
    } finally {
      setSuggesting(false);
    }
  }

  function handleAcceptSuggestion(item: ArrangementItem) {
    const task = backlog.find((t) => t.id === item.task_id);
    if (!task) return;
    schedule({ task, date: item.suggested_date, time: item.suggested_time ?? undefined });
    setSuggestions((prev) => prev.filter((s) => s.task_id !== item.task_id));
  }

  async function handleAcceptAll() {
    const remaining = [...suggestions];
    let successCount = 0;
    let failCount = 0;
    for (let i = 0; i < remaining.length; i++) {
      setAcceptProgress(`Scheduling ${i + 1} of ${remaining.length}...`);
      const item = remaining[i];
      const task = backlog.find((t) => t.id === item.task_id);
      if (!task) {
        failCount++;
        continue;
      }
      try {
        schedule({ task, date: item.suggested_date, time: item.suggested_time ?? undefined });
        successCount++;
      } catch {
        failCount++;
      }
    }
    setSuggestions([]);
    setWeekSummary(null);
    setAcceptProgress(
      failCount > 0
        ? `Scheduled ${successCount} of ${remaining.length}. ${failCount} failed.`
        : null
    );
    if (!failCount) setAcceptProgress(null);
  }

  function handleSkip() {
    setSuggestions([]);
    setWeekSummary(null);
  }

  function handleChipClick(task: Task) {
    openTaskDetail?.(task);
  }

  const hasSuggestions = suggestions.length > 0;
  const suggestionsByDay = useMemo(() => {
    const groups: Record<string, ArrangementItem[]> = {};
    for (const s of suggestions) {
      if (!groups[s.suggested_date]) groups[s.suggested_date] = [];
      groups[s.suggested_date].push(s);
    }
    return Object.entries(groups).sort(([a], [b]) => a.localeCompare(b));
  }, [suggestions]);

  // State B — Suggestions
  if (hasSuggestions) {
    return (
      <div className="flex flex-col h-full">
        <div className="px-6 py-5">
          <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
            Jarvis suggests
          </div>
          <p className="text-[13px] text-text-muted">
            Here&rsquo;s how I&rsquo;d arrange your week.
          </p>
        </div>

        <div className="flex-1 overflow-y-auto px-6">
          {weekSummary && (
            <div className="bg-[#211d18] border border-border-default rounded-md p-3 mb-4">
              <p className="text-[11px] text-text-muted italic leading-relaxed">
                &ldquo;{weekSummary}&rdquo;
              </p>
            </div>
          )}

          {suggestionsByDay.map(([dateStr, items]) => {
            const d = new Date(dateStr + "T00:00:00");
            const label = d.toLocaleDateString("en-US", {
              weekday: "short",
              month: "short",
              day: "numeric",
            });
            return (
              <div key={dateStr} className="mb-4">
                <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
                  {label}
                </div>
                <div className="space-y-1.5">
                  {items.map((item) => {
                    const task = backlog.find((t) => t.id === item.task_id);
                    if (!task) return null;
                    return (
                      <DraggableTaskChip
                        key={item.task_id}
                        task={task}
                        dragId={`suggestion-${item.task_id}`}
                        dragData={{
                          type: "suggestion",
                          task,
                          suggestedTime: item.suggested_time,
                          reasoning: item.reasoning,
                        }}
                        suggestedTime={item.suggested_time}
                        reasoning={item.reasoning}
                        onAccept={() => handleAcceptSuggestion(item)}
                        onClick={() => handleChipClick(task)}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}

          {acceptProgress && (
            <p className="text-[11px] text-text-muted italic mt-2">{acceptProgress}</p>
          )}
        </div>

        <div className="px-6 py-4 border-t border-border-subtle flex gap-2">
          <button
            onClick={handleAcceptAll}
            className="flex-1 bg-accent-gold text-[#1a1612] py-2 rounded-md text-[11px] font-semibold"
          >
            Accept all
          </button>
          <button
            onClick={handleSkip}
            className="flex-1 border border-border-default text-text-dim py-2 rounded-md text-[11px]"
          >
            Skip
          </button>
        </div>
      </div>
    );
  }

  // State A — Idle
  return (
    <div className="flex flex-col h-full">
      <div className="px-6 py-5">
        <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
          Jarvis
        </div>
        <p className="text-[13px] text-text-muted">Planning your week</p>
      </div>

      <div className="flex-1 overflow-y-auto px-6" ref={setBacklogDropRef}>
        {/* Notices */}
        {insights.length > 0 && (
          <div className="bg-[#211d18] border border-border-default rounded-md p-3 mb-4">
            <div className="text-[9px] uppercase tracking-wider text-accent-gold mb-2">
              Notices
            </div>
            <div className="space-y-2">
              {insights.map((insight, i) => (
                <div key={i} className="flex gap-2 items-start">
                  <span className={`text-[11px] mt-0.5 ${SEVERITY_DOT[insight.severity] ?? "text-text-dim"}`}>
                    &#9679;
                  </span>
                  <div>
                    <div className="text-[11px] text-text-primary">{insight.message}</div>
                    {insight.detail && (
                      <div className="text-[10px] text-text-dim">{insight.detail}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Plan CTA */}
        <button
          onClick={handlePlanWeek}
          disabled={suggesting || backlog.length === 0}
          className="w-full bg-accent-gold text-[#1a1612] py-2.5 rounded-md text-[12px] font-semibold disabled:opacity-50 mb-4"
        >
          {suggesting
            ? "Thinking…"
            : planWeek.isError
              ? "Couldn’t get suggestions — try again"
              : "Plan my week"}
        </button>

        {/* Backlog drop zone indicator */}
        {isBacklogOver && (
          <div className="border-2 border-dashed border-accent-gold rounded-md p-3 mb-3 text-center">
            <span className="text-[11px] text-accent-gold">Drop to unschedule</span>
          </div>
        )}

        {/* Backlog list */}
        <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
          Backlog &middot; {backlog.length} tasks
        </div>

        {backlog.length === 0 && (
          <p className="text-[11px] text-text-dim italic">
            Backlog is empty &mdash; add tasks to get started.
          </p>
        )}

        <div className="space-y-1.5">
          {overdueTasks.map(({ task, overdueDays }) => (
            <DraggableTaskChip
              key={task.id}
              task={task}
              dragId={`backlog-${task.id}`}
              dragData={{ type: "backlog", task }}
              overdueDays={overdueDays}
              onClick={() => handleChipClick(task)}
            />
          ))}
          {unscheduledTasks.map((task) => (
            <DraggableTaskChip
              key={task.id}
              task={task}
              dragId={`backlog-${task.id}`}
              dragData={{ type: "backlog", task }}
              onClick={() => handleChipClick(task)}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Verify compilation**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/JarvisTasksRail.tsx
git commit -m "feat: add JarvisTasksRail with idle and suggestion states"
```

---

## Task 8: Frontend — DnD integration in AppShell, DaySection, TaskCard

**Files:**
- Modify: `frontend/src/components/AppShell.tsx`
- Modify: `frontend/src/components/DaySection.tsx`
- Modify: `frontend/src/components/TaskCard.tsx`
- Modify: `frontend/src/components/CompanionRail.tsx`
- Modify: `frontend/src/lib/pages.ts`

- [ ] **Step 1: Wrap AppShell with DndContext**

Rewrite `frontend/src/components/AppShell.tsx`:

```tsx
import { DndContext, DragOverlay, type DragEndEvent, type DragStartEvent } from "@dnd-kit/core";
import { useState } from "react";
import { Outlet } from "react-router-dom";
import { useTasksPageStore } from "../stores/tasksPageStore";
import type { Task } from "../types/api";
import { BellDropdown } from "./BellDropdown";
import { CompanionRail } from "./CompanionRail";
import { DraggableTaskChip } from "./DraggableTaskChip";
import { TopNav } from "./TopNav";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  const { onDragEnd } = useTasksPageStore();
  const [activeDragData, setActiveDragData] = useState<Record<string, unknown> | null>(null);

  function handleDragStart(event: DragStartEvent) {
    setActiveDragData(event.active.data.current as Record<string, unknown>);
  }

  function handleDragEnd(event: DragEndEvent) {
    setActiveDragData(null);
    onDragEnd?.(event);
  }

  const dragTask = activeDragData?.task as Task | undefined;

  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
      />
      <DndContext onDragStart={handleDragStart} onDragEnd={handleDragEnd}>
        <div className="flex flex-col md:flex-row flex-1">
          <main className="flex-1 flex justify-center">
            <div className="w-full max-w-[640px] px-6 py-8 md:px-12 md:py-10">
              <Outlet />
            </div>
          </main>
          <CompanionRail />
        </div>
        <DragOverlay>
          {dragTask && (
            <div className="rotate-2 shadow-lg">
              <DraggableTaskChip
                task={dragTask}
                dragId="overlay"
                dragData={{}}
                suggestedTime={(activeDragData?.suggestedTime as string) ?? null}
                reasoning={(activeDragData?.reasoning as string) ?? null}
                onClick={() => {}}
              />
            </div>
          )}
        </DragOverlay>
      </DndContext>
    </div>
  );
}
```

- [ ] **Step 2: Make DaySection a drop target and remove ghost rendering**

Rewrite `frontend/src/components/DaySection.tsx`:

```tsx
import { useDndContext, useDroppable } from "@dnd-kit/core";
import type { Task } from "../types/api";
import { InlineTaskInput } from "./InlineTaskInput";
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

export function DaySection({
  date,
  tasks,
  isToday,
  onUpdate,
  onOpenDetail,
}: Props) {
  const d = new Date(date + "T00:00:00");
  const dayName = WEEKDAYS[d.getDay()];
  const monthName = MONTHS[d.getMonth()];
  const dayNum = d.getDate();
  const taskCount = tasks.length;

  const { setNodeRef, isOver } = useDroppable({
    id: `day-${date}`,
    data: { zone: "day", date },
  });

  const { active } = useDndContext();
  const isDragActive = active !== null;

  return (
    <div
      ref={setNodeRef}
      className={`mb-7 rounded-lg transition-colors ${
        isOver
          ? "border-2 border-solid border-accent-gold bg-accent-gold-pale"
          : isDragActive
            ? "border border-dashed border-accent-gold-pale"
            : ""
      }`}
      id={`day-${date}`}
      style={isDragActive || isOver ? { padding: "8px" } : undefined}
    >
      <div className="flex justify-between items-center mb-3">
        <span className="text-[10px] uppercase tracking-wider text-text-dim">
          {dayName}, {monthName} {dayNum}
          {isToday && " — Today"}
        </span>
        <span className="text-[10px] text-text-dim">
          {taskCount} {taskCount === 1 ? "task" : "tasks"}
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

      <InlineTaskInput scheduledDate={date} onCreated={onUpdate} />
    </div>
  );
}
```

- [ ] **Step 3: Make TaskCard draggable**

In `frontend/src/components/TaskCard.tsx`, add draggable support. Rewrite the file:

```tsx
import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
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

  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: `task-${task.id}`,
    data: { type: "scheduled", task },
  });

  const style = transform
    ? { transform: CSS.Translate.toString(transform), opacity: isDragging ? 0.5 : 1 }
    : undefined;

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
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      className={`bg-bg-card border border-border-default rounded-lg p-3 flex items-start gap-3 cursor-grab active:cursor-grabbing hover:border-border-focus transition-colors ${borderClass} ${isDone ? "opacity-50" : ""} ${isDragging ? "opacity-50" : ""}`}
    >
      <button
        onClick={handleCheck}
        className={`w-[18px] h-[18px] rounded-full border-[1.5px] shrink-0 mt-0.5 flex items-center justify-center transition-colors ${
          isDone
            ? "bg-accent-gold border-accent-gold"
            : "border-border-default hover:border-accent-gold"
        }`}
      >
        {isDone && <span className="text-white text-[10px]">&#10003;</span>}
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
              &#8627; goal
            </span>
          )}
          {task.effort_level && task.effort_category && (
            <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
              {task.effort_level} &middot; {task.effort_category}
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

- [ ] **Step 4: Update CompanionRail to branch for tasks page**

In `frontend/src/components/CompanionRail.tsx`, add the import and conditional rendering.

Add import at the top:
```tsx
import { JarvisTasksRail } from "./JarvisTasksRail";
```

Replace the content area (lines 89-108) inside the `flex-1 flex-col` div:

```tsx
<div className={`${isCollapsed ? "hidden md:flex" : "flex"} flex-1 flex-col`}>
  {pageId === "tasks" ? (
    <JarvisTasksRail />
  ) : (
    <>
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {editing ? (
          <RailEditMode
            enabledWidgets={visibleWidgets}
            availableWidgets={availableWidgets}
            onReorder={(widgets) => update({ enabled_widgets: widgets })}
            onRemove={(id) => {
              const next = (settings?.enabled_widgets ?? []).filter((w) => w !== id);
              update({ enabled_widgets: next });
            }}
            onAdd={(id) => {
              const next = [...(settings?.enabled_widgets ?? []), id];
              update({ enabled_widgets: next });
            }}
            onDone={() => setEditing(false)}
          />
        ) : (
          visibleWidgets.map((id) => <RailWidget key={id} widgetId={id} />)
        )}
      </div>
      <div className="px-6 py-4 border-t border-border-subtle">
        {!editing && (
          <button
            onClick={() => setEditing(true)}
            className="text-xs text-text-dim hover:text-text-primary flex items-center gap-1"
          >
            <span>⚙</span> Manage widgets
          </button>
        )}
      </div>
    </>
  )}
</div>
```

- [ ] **Step 5: Clear tasks page default rail widgets**

In `frontend/src/lib/pages.ts`, update the tasks entry (line 48-54):

```ts
  tasks: {
    id: "tasks",
    supportedWidgets: [
      "task_backlog_peek", "task_patterns", "open_loops", "open_goals", "momentum",
    ],
    defaultRailWidgets: [],
  },
```

- [ ] **Step 6: Verify compilation**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 7: Commit**

```bash
git add frontend/src/components/AppShell.tsx frontend/src/components/DaySection.tsx frontend/src/components/TaskCard.tsx frontend/src/components/CompanionRail.tsx frontend/src/lib/pages.ts
git commit -m "feat: add DnD context, droppable day sections, draggable task cards, tasks rail routing"
```

---

## Task 9: Frontend — Rewire Tasks page

**Files:**
- Modify: `frontend/src/pages/Tasks.tsx`

- [ ] **Step 1: Rewrite Tasks page — remove ghosts, add store registration + drag handler**

Rewrite `frontend/src/pages/Tasks.tsx`:

```tsx
import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { DaySection } from "../components/DaySection";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { WeekStrip } from "../components/WeekStrip";
import { useBacklog } from "../hooks/useBacklog";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

export default function Tasks() {
  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatLocalDate(monday);
  const { tasks, loading } = useWeekTasks(weekStart);
  const { tasks: backlog } = useBacklog();
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const { schedule, unschedule, reschedule } = useScheduleTask(weekStart);
  const { removeSuggestion } = useTasksPageStore();

  const today = formatLocalDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatLocalDate(d);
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

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      const source = event.active.data.current as Record<string, unknown> | undefined;
      const target = event.over?.data.current as Record<string, unknown> | undefined;
      if (!source || !target) return;

      const zone = target.zone as string;
      const sourceType = source.type as string;
      const task = source.task as Task;

      if (zone === "day") {
        const date = target.date as string;
        if (sourceType === "backlog") {
          schedule({ task, date });
        } else if (sourceType === "suggestion") {
          schedule({
            task,
            date,
            time: (source.suggestedTime as string) ?? undefined,
          });
          removeSuggestion?.(task.id);
        } else if (sourceType === "scheduled" && task.scheduled_date !== date) {
          reschedule({ task, date });
        }
      } else if (zone === "backlog") {
        if (sourceType === "scheduled") {
          unschedule({ task });
        }
      }
    },
    [schedule, unschedule, reschedule, removeSuggestion]
  );

  useEffect(() => {
    tasksPageStore.register({
      onDragEnd: handleDragEnd,
      openTaskDetail: setDetailTask,
    });
    return () => tasksPageStore.clear();
  }, [handleDragEnd]);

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
        <button
          onClick={() => {
            document
              .getElementById(`day-${today}`)
              ?.scrollIntoView({ behavior: "smooth" });
          }}
          className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium"
        >
          + Add
        </button>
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
              onUpdate={() => {}}
              onOpenDetail={setDetailTask}
            />
          ))
      )}

      {detailTask && (
        <TaskDetailModal
          task={detailTask}
          onClose={() => setDetailTask(null)}
          onUpdate={() => {}}
        />
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify compilation**

```bash
cd frontend && npx tsc --noEmit
```
Expected: No type errors

- [ ] **Step 3: Manual smoke test**

```bash
cd /Users/arampalli/code/misc/jarvis && make dev
```

Test in browser at `http://localhost:5173/tasks`:
1. Rail shows "Jarvis / Planning your week" with insights and backlog
2. Backlog chips are visible and draggable
3. Day sections highlight when dragging over them
4. Dropping a chip on a day section schedules the task (appears in day)
5. Dragging a task card from one day to another reschedules it
6. Dragging a task card to the rail backlog zone unschedules it
7. "Plan my week" button triggers the LLM and shows suggestions
8. ✓ button on suggestions accepts individual tasks
9. "Accept all" batch-accepts
10. "Skip" clears suggestions

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/Tasks.tsx
git commit -m "feat: rewire Tasks page — remove ghosts, add DnD handler and store registration"
```

---

## Task 10: Lint, format, and final verification

**Files:** All modified files

- [ ] **Step 1: Run backend lint and format**

```bash
cd backend && ruff check . && ruff format .
```

- [ ] **Step 2: Run backend tests**

```bash
cd backend && python -m pytest -v
```
Expected: All tests pass

- [ ] **Step 3: Run frontend lint and format**

```bash
cd frontend && npm run lint && npm run format
```

- [ ] **Step 4: Run frontend type check**

```bash
cd frontend && npx tsc --noEmit
```

- [ ] **Step 5: Run frontend tests**

```bash
cd frontend && npx vitest run
```

- [ ] **Step 6: Fix any issues found and commit**

```bash
git add -A
git commit -m "fix: lint and format fixes for rail-as-brain implementation"
```
