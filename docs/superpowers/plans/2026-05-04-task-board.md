# Task Board Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a kanban-style board view at `/tasks?view=board` that groups every task by status across six columns (Pending review, Backlog, Scheduled, In progress, Done, Skipped), with drag-to-change-status and overdue highlighting in the Scheduled column.

**Architecture:** The existing weekly agenda at `/tasks` becomes the "Week view" tab; a new `TaskBoard` component renders the "Board view" tab, selected via `?view=board`. A new backend endpoint `GET /api/tasks/board` returns all six status buckets in one payload (done/skipped windowed to 30 days). Drag-and-drop uses `@dnd-kit/core`; dropping onto the Scheduled column opens an inline `react-datepicker` popover; dropping onto Skipped opens an inline reason popover. Everything flows through existing status semantics — no backend model changes.

**Tech Stack:** Python/FastAPI, SQLAlchemy, React 19, TypeScript, Tailwind CSS v4, `@dnd-kit/core`, `@dnd-kit/utilities`, `react-datepicker`

**Spec:** `docs/superpowers/specs/2026-05-02-task-board-design.md`

---

## File Structure

### Backend — new files

_None._

### Backend — modified files

| File | Changes |
|------|---------|
| `backend/app/domains/tasks/schemas.py` | Add `BoardResponse` Pydantic schema |
| `backend/app/domains/tasks/service.py` | Add `list_board_tasks(db, user_id)` function |
| `backend/app/domains/tasks/router.py` | Add `GET /api/tasks/board` route |
| `backend/tests/domains/test_tasks.py` | Add tests for board endpoint |

### Frontend — new files

| File | Responsibility |
|------|---------------|
| `frontend/src/hooks/useBoardTasks.ts` | Fetches + refreshes the board payload (six buckets) |
| `frontend/src/components/TasksViewTabs.tsx` | Week / Board tab switcher, hides Board on `<768px` viewports |
| `frontend/src/components/BoardCard.tsx` | Draggable compact task-card variant for the board |
| `frontend/src/components/BoardColumn.tsx` | Single column: header + droppable area + card list |
| `frontend/src/components/TaskBoard.tsx` | Six-column horizontal layout; owns DndContext and drag/drop logic |
| `frontend/src/components/DatePickerPopover.tsx` | Inline date-picker popover for drop-to-Scheduled |
| `frontend/src/components/SkipReasonPopover.tsx` | Inline reason-input popover for drop-to-Skipped |
| `frontend/src/__tests__/TaskBoard.test.tsx` | Vitest tests for TaskBoard |
| `frontend/src/__tests__/TasksViewTabs.test.tsx` | Vitest tests for the tab switcher |

### Frontend — modified files

| File | Changes |
|------|---------|
| `frontend/src/api/tasks.ts` | Add `listBoardTasks()` |
| `frontend/src/types/api.ts` | Add `BoardTasks` and `BoardStatus` types |
| `frontend/src/pages/Tasks.tsx` | Read `?view` from URL, render tabs, render either the week sections or `<TaskBoard>`; adapt header per tab |
| `frontend/package.json` | Add `@dnd-kit/core`, `@dnd-kit/utilities`, `react-datepicker`, `@types/react-datepicker` |

---

## Task 1: Backend — `BoardResponse` schema

**Files:**
- Modify: `backend/app/domains/tasks/schemas.py`

- [ ] **Step 1: Add the schema**

Append to `backend/app/domains/tasks/schemas.py`:

```python
class BoardResponse(BaseModel):
    pending_review: list[TaskResponse]
    confirmed: list[TaskResponse]
    scheduled: list[TaskResponse]
    in_progress: list[TaskResponse]
    done: list[TaskResponse]
    skipped: list[TaskResponse]
```

- [ ] **Step 2: Verify it imports**

Run: `cd backend && python -c "from app.domains.tasks.schemas import BoardResponse; print(BoardResponse.model_fields.keys())"`
Expected: `dict_keys(['pending_review', 'confirmed', 'scheduled', 'in_progress', 'done', 'skipped'])`

- [ ] **Step 3: Commit**

```bash
git add backend/app/domains/tasks/schemas.py
git commit -m "feat(tasks): add BoardResponse schema for board endpoint"
```

---

## Task 2: Backend — `list_board_tasks` service (failing tests first)

**Files:**
- Test: `backend/tests/domains/test_tasks.py`
- Modify: `backend/app/domains/tasks/service.py`

- [ ] **Step 1: Write failing tests**

Append to `backend/tests/domains/test_tasks.py`:

```python
from datetime import UTC, datetime, timedelta


async def test_board_returns_all_six_buckets(client, auth_headers):
    res = await client.get("/api/tasks/board", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    for key in ["pending_review", "confirmed", "scheduled", "in_progress", "done", "skipped"]:
        assert key in body
        assert isinstance(body[key], list)


async def test_board_buckets_by_status(client, auth_headers):
    # confirmed (via POST without scheduled_date)
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "In backlog"})
    # scheduled
    s = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Has a date", "scheduled_date": "2026-05-10"},
    )
    # in_progress
    ip = await client.post("/api/tasks", headers=auth_headers, json={"title": "Working"})
    await client.patch(
        f"/api/tasks/{ip.json()['id']}", headers=auth_headers, json={"status": "in_progress"}
    )

    res = await client.get("/api/tasks/board", headers=auth_headers)
    body = res.json()
    assert [t["id"] for t in body["confirmed"]] == [c.json()["id"]]
    assert [t["id"] for t in body["scheduled"]] == [s.json()["id"]]
    assert [t["id"] for t in body["in_progress"]] == [ip.json()["id"]]


async def test_board_done_windowed_to_30_days(client, auth_headers, db):
    from app.domains.tasks.models import Task

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Recent"})
    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old"})
    await client.patch(
        f"/api/tasks/{recent.json()['id']}", headers=auth_headers, json={"status": "done"}
    )
    await client.patch(
        f"/api/tasks/{old.json()['id']}", headers=auth_headers, json={"status": "done"}
    )
    # Backdate old to 40 days ago
    old_row = await db.get(Task, old.json()["id"])
    old_row.completed_at = datetime.now(UTC) - timedelta(days=40)
    await db.flush()

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["done"]]
    assert recent.json()["id"] in ids
    assert old.json()["id"] not in ids


async def test_board_skipped_windowed_to_30_days(client, auth_headers, db):
    from app.domains.tasks.models import Task

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Recent skip"})
    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old skip"})
    await client.post(f"/api/tasks/{recent.json()['id']}/skip", headers=auth_headers)
    await client.post(f"/api/tasks/{old.json()['id']}/skip", headers=auth_headers)
    # Backdate old's updated_at to 40 days ago
    old_row = await db.get(Task, old.json()["id"])
    old_row.updated_at = datetime.now(UTC) - timedelta(days=40)
    await db.flush()

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["skipped"]]
    assert recent.json()["id"] in ids
    assert old.json()["id"] not in ids


async def test_board_scheduled_includes_overdue(client, auth_headers):
    past = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Overdue", "scheduled_date": "2000-01-01"},
    )
    future = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Upcoming", "scheduled_date": "2099-01-01"},
    )

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["scheduled"]]
    assert past.json()["id"] in ids
    assert future.json()["id"] in ids


async def test_board_is_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "b1@e.com", "password": "p", "name": "B1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "b2@e.com", "password": "p", "name": "B2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post("/api/tasks", headers=h1, json={"title": "u1 only"})

    res = await client.get("/api/tasks/board", headers=h2)
    assert res.status_code == 200
    all_tasks = sum(len(v) for v in res.json().values())
    assert all_tasks == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/domains/test_tasks.py -k board -v`
Expected: All six new tests FAIL with 404 on `/api/tasks/board`.

- [ ] **Step 3: Implement `list_board_tasks` service**

Append to `backend/app/domains/tasks/service.py`:

```python
BOARD_WINDOW_DAYS = 30


async def list_board_tasks(db: AsyncSession, user_id: str) -> dict[str, list[Task]]:
    cutoff = datetime.now(UTC) - timedelta(days=BOARD_WINDOW_DAYS)

    async def q(*conds):
        res = await db.execute(select(Task).where(Task.user_id == user_id, *conds))
        return list(res.scalars().all())

    return {
        "pending_review": await q(Task.status == "pending_review"),
        "confirmed": await q(Task.status == "confirmed"),
        "scheduled": await q(Task.status == "scheduled"),
        "in_progress": await q(Task.status == "in_progress"),
        "done": await q(Task.status == "done", Task.completed_at >= cutoff),
        "skipped": await q(Task.status == "skipped", Task.updated_at >= cutoff),
    }
```

- [ ] **Step 4: Add the route**

In `backend/app/domains/tasks/router.py`, add `BoardResponse` and `list_board_tasks` to the existing imports (alongside the other imports from `schemas` and `service`), then add the route **before** the `/{task_id}` routes so FastAPI doesn't match `board` as a task id:

```python
from app.domains.tasks.schemas import (
    ArrangeWeekResponse,
    BoardResponse,
    DeferRequest,
    # ... existing entries
)
from app.domains.tasks.service import (
    complete_task,
    create_task,
    defer_task,
    delete_task,
    get_task,
    list_backlog,
    list_board_tasks,
    list_tasks,
    # ... existing entries
)
```

Add the route right after `list_backlog_route` (around line 77):

```python
@router.get("/board", response_model=BoardResponse)
async def list_board_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    buckets = await list_board_tasks(db, current_user.id)
    return BoardResponse(
        pending_review=[TaskResponse.model_validate(t) for t in buckets["pending_review"]],
        confirmed=[TaskResponse.model_validate(t) for t in buckets["confirmed"]],
        scheduled=[TaskResponse.model_validate(t) for t in buckets["scheduled"]],
        in_progress=[TaskResponse.model_validate(t) for t in buckets["in_progress"]],
        done=[TaskResponse.model_validate(t) for t in buckets["done"]],
        skipped=[TaskResponse.model_validate(t) for t in buckets["skipped"]],
    )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd backend && pytest tests/domains/test_tasks.py -k board -v`
Expected: All six board tests PASS.

- [ ] **Step 6: Run the full test file to guard against regressions**

Run: `cd backend && pytest tests/domains/test_tasks.py -v`
Expected: All tests pass, including the pre-existing ones.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/tasks/service.py backend/app/domains/tasks/router.py backend/tests/domains/test_tasks.py
git commit -m "feat(tasks): add GET /api/tasks/board endpoint with 30-day window on done/skipped"
```

---

## Task 3: Frontend — install board dependencies

**Files:**
- Modify: `frontend/package.json`

- [ ] **Step 1: Install runtime + type packages**

Run: `cd frontend && npm install @dnd-kit/core @dnd-kit/utilities react-datepicker && npm install -D @types/react-datepicker`

Expected: installs four packages, updates `package.json` and `package-lock.json`, no peer warnings fatal.

- [ ] **Step 2: Verify imports resolve**

Run: `cd frontend && npx tsc --noEmit -p . 2>&1 | head -20`
Expected: No errors. (If existing unrelated TS errors exist, confirm they were present before this task — if so, leave them for a separate cleanup.)

- [ ] **Step 3: Commit**

```bash
git add frontend/package.json frontend/package-lock.json
git commit -m "chore(frontend): add @dnd-kit and react-datepicker for task board"
```

---

## Task 4: Frontend — `BoardTasks` type

**Files:**
- Modify: `frontend/src/types/api.ts`

- [ ] **Step 1: Add the type**

Append to `frontend/src/types/api.ts`:

```ts
export type BoardStatus =
  | "pending_review"
  | "confirmed"
  | "scheduled"
  | "in_progress"
  | "done"
  | "skipped";

export interface BoardTasks {
  pending_review: Task[];
  confirmed: Task[];
  scheduled: Task[];
  in_progress: Task[];
  done: Task[];
  skipped: Task[];
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/types/api.ts
git commit -m "feat(types): add BoardTasks and BoardStatus types"
```

---

## Task 5: Frontend — `listBoardTasks` API function

**Files:**
- Modify: `frontend/src/api/tasks.ts`

- [ ] **Step 1: Add the API function**

Edit `frontend/src/api/tasks.ts`. Replace the first import line with:

```ts
import type {
  ArrangeWeekResponse,
  BoardTasks,
  ParsedTask,
  Task,
  TaskCreate,
  TaskEvent,
} from "../types/api";
```

Then append a new export at the end of the file:

```ts
export async function listBoardTasks(): Promise<BoardTasks> {
  const res = await api.get<BoardTasks>("/tasks/board");
  return res.data;
}
```

- [ ] **Step 2: Verify typecheck**

Run: `cd frontend && npx tsc --noEmit -p .`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/api/tasks.ts
git commit -m "feat(api): add listBoardTasks() wrapping GET /tasks/board"
```

---

## Task 6: Frontend — `useBoardTasks` hook

**Files:**
- Create: `frontend/src/hooks/useBoardTasks.ts`

- [ ] **Step 1: Create the hook**

Write to `frontend/src/hooks/useBoardTasks.ts`:

```ts
import { useCallback, useEffect, useState } from "react";
import { listBoardTasks } from "../api/tasks";
import type { BoardTasks } from "../types/api";

const EMPTY_BOARD: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

export function useBoardTasks() {
  const [board, setBoard] = useState<BoardTasks>(EMPTY_BOARD);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listBoardTasks();
      setBoard(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { board, setBoard, loading, refresh };
}
```

Note: `setBoard` is exposed so `TaskBoard` can apply optimistic updates before `refresh()` rehydrates from the server.

- [ ] **Step 2: Commit**

```bash
git add frontend/src/hooks/useBoardTasks.ts
git commit -m "feat(hooks): add useBoardTasks for board data fetching"
```

---

## Task 7: Frontend — `TasksViewTabs` component (failing test first)

**Files:**
- Test: `frontend/src/__tests__/TasksViewTabs.test.tsx`
- Create: `frontend/src/components/TasksViewTabs.tsx`

- [ ] **Step 1: Write the failing test**

Write to `frontend/src/__tests__/TasksViewTabs.test.tsx`:

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TasksViewTabs } from "../components/TasksViewTabs";

describe("TasksViewTabs", () => {
  it("renders both tab labels", () => {
    render(<TasksViewTabs value="week" onChange={vi.fn()} />);
    expect(screen.getByRole("tab", { name: /week view/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /board view/i })).toBeInTheDocument();
  });

  it("marks the active tab with aria-selected", () => {
    render(<TasksViewTabs value="board" onChange={vi.fn()} />);
    expect(screen.getByRole("tab", { name: /board view/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tab", { name: /week view/i })).toHaveAttribute(
      "aria-selected",
      "false",
    );
  });

  it("calls onChange with the clicked tab value", () => {
    const onChange = vi.fn();
    render(<TasksViewTabs value="week" onChange={onChange} />);
    fireEvent.click(screen.getByRole("tab", { name: /board view/i }));
    expect(onChange).toHaveBeenCalledWith("board");
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/TasksViewTabs.test.tsx`
Expected: FAIL — component does not exist.

- [ ] **Step 3: Implement the component**

Write to `frontend/src/components/TasksViewTabs.tsx`:

```tsx
export type TasksView = "week" | "board";

interface Props {
  value: TasksView;
  onChange: (v: TasksView) => void;
}

// hidden md:flex — the board tab row is entirely hidden on viewports <768px.
// The board view itself is not built for narrow screens; the week view is
// the mobile-friendly default.
export function TasksViewTabs({ value, onChange }: Props) {
  const tabs: { key: TasksView; label: string }[] = [
    { key: "week", label: "Week view" },
    { key: "board", label: "Board view" },
  ];

  return (
    <div
      role="tablist"
      aria-label="Tasks view"
      className="hidden md:flex border-b border-border-default mb-4"
    >
      {tabs.map((t) => {
        const active = t.key === value;
        return (
          <button
            key={t.key}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.key)}
            className={`px-4 py-2 text-xs border-b-2 -mb-px transition-colors ${
              active
                ? "text-text-primary border-accent-gold font-medium"
                : "text-text-muted border-transparent hover:text-text-primary"
            }`}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd frontend && npm test -- --run src/__tests__/TasksViewTabs.test.tsx`
Expected: all 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/TasksViewTabs.tsx frontend/src/__tests__/TasksViewTabs.test.tsx
git commit -m "feat(tasks): add TasksViewTabs week/board switcher"
```

---

## Task 8: Frontend — `BoardCard` presentational component

**Files:**
- Create: `frontend/src/components/BoardCard.tsx`

This task creates the **visual** card only. DnD wiring comes in Task 11 (we'll add `useDraggable` then).

- [ ] **Step 1: Create the component**

Write to `frontend/src/components/BoardCard.tsx`:

```tsx
import type { BoardStatus, Task } from "../types/api";

interface Props {
  task: Task;
  column: BoardStatus;
  onOpen: (task: Task) => void;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function BoardCard({ task, column, onOpen }: Props) {
  const today = new Date().toISOString().slice(0, 10);
  const isOverdue =
    column === "scheduled" &&
    task.scheduled_date !== null &&
    task.scheduled_date < today;

  const borderClass = isOverdue
    ? "border-l-2 border-l-accent-red"
    : task.priority <= 2
      ? "border-l-2 border-l-accent-red"
      : "";

  return (
    <button
      type="button"
      onClick={() => onOpen(task)}
      data-task-id={task.id}
      className={`w-full text-left bg-bg-card border border-border-default rounded-lg p-2.5 mb-2 hover:border-border-focus transition-colors ${borderClass}`}
    >
      <p className="text-[13px] leading-snug text-text-primary">{task.title}</p>

      <div className="flex flex-wrap gap-1.5 mt-1.5">
        <span className="text-[9px] uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
          P{task.priority}
        </span>
        {task.estimated_minutes && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
            ~{task.estimated_minutes}m
          </span>
        )}
        {task.goal_id && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
            ↳ goal
          </span>
        )}
      </div>

      {column === "scheduled" && task.scheduled_date && (
        <p
          className={`text-[10px] mt-1.5 ${
            isOverdue ? "text-accent-red font-medium" : "text-text-dim"
          }`}
        >
          {isOverdue ? "Overdue · " : ""}
          {formatDate(task.scheduled_date)}
        </p>
      )}

      {task.due_date && column !== "scheduled" && (
        <p className="text-[10px] text-text-dim mt-1.5">
          due {formatDate(task.due_date)}
        </p>
      )}
    </button>
  );
}
```

- [ ] **Step 2: Verify typecheck**

Run: `cd frontend && npx tsc --noEmit -p .`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/BoardCard.tsx
git commit -m "feat(tasks): add BoardCard compact task card for board view"
```

---

## Task 9: Frontend — `BoardColumn` component

**Files:**
- Create: `frontend/src/components/BoardColumn.tsx`

This task creates the **visual** column only. Droppable wiring comes in Task 11.

- [ ] **Step 1: Create the component**

Write to `frontend/src/components/BoardColumn.tsx`:

```tsx
import type { ReactNode } from "react";
import type { BoardStatus } from "../types/api";

interface Props {
  status: BoardStatus;
  label: string;
  count: number;
  overdueCount?: number;
  children: ReactNode;
}

export function BoardColumn({ status, label, count, overdueCount = 0, children }: Props) {
  const suffix = overdueCount > 0 ? ` (${overdueCount} overdue)` : "";

  return (
    <div
      data-column={status}
      className="flex flex-col w-[220px] shrink-0 bg-bg-rail border border-border-subtle rounded-lg p-2.5 max-h-[calc(100vh-220px)]"
    >
      <header className="flex justify-between items-baseline mb-2 px-1">
        <span className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          {label}
        </span>
        <span className="text-[10px] text-text-dim">
          {count}
          {suffix}
        </span>
      </header>

      <div className="flex-1 overflow-y-auto min-h-[40px]">
        {count === 0 ? (
          <p className="text-[11px] text-text-dim italic px-1 py-2">No tasks</p>
        ) : (
          children
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/BoardColumn.tsx
git commit -m "feat(tasks): add BoardColumn with header, count, and scrollable body"
```

---

## Task 10: Frontend — `TaskBoard` minimum viable layout (no DnD yet)

**Files:**
- Create: `frontend/src/components/TaskBoard.tsx`

- [ ] **Step 1: Create the component**

Write to `frontend/src/components/TaskBoard.tsx`:

```tsx
import { useCallback } from "react";
import { useBoardTasks } from "../hooks/useBoardTasks";
import type { BoardStatus, BoardTasks, Task } from "../types/api";
import { BoardCard } from "./BoardCard";
import { BoardColumn } from "./BoardColumn";

interface Props {
  onOpenDetail: (task: Task) => void;
  refreshKey?: number;
}

const COLUMN_ORDER: { status: BoardStatus; label: string }[] = [
  { status: "pending_review", label: "Pending review" },
  { status: "confirmed", label: "Backlog" },
  { status: "scheduled", label: "Scheduled" },
  { status: "in_progress", label: "In progress" },
  { status: "done", label: "Done" },
  { status: "skipped", label: "Skipped" },
];

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

// Column-local sort functions. Kept per-column so Phase 6 can swap in
// AI-driven ordering for a single column without touching the board shell.
function sortFor(status: BoardStatus, tasks: Task[]): Task[] {
  const today = todayIso();
  switch (status) {
    case "pending_review":
    case "confirmed":
      return [...tasks].sort(
        (a, b) =>
          a.priority - b.priority ||
          b.created_at.localeCompare(a.created_at),
      );
    case "scheduled": {
      const overdue: Task[] = [];
      const upcoming: Task[] = [];
      for (const t of tasks) {
        if (t.scheduled_date && t.scheduled_date < today) overdue.push(t);
        else upcoming.push(t);
      }
      overdue.sort((a, b) =>
        (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? ""),
      );
      upcoming.sort((a, b) => {
        const byDate = (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? "");
        if (byDate !== 0) return byDate;
        return (a.scheduled_time ?? "").localeCompare(b.scheduled_time ?? "");
      });
      return [...overdue, ...upcoming];
    }
    case "in_progress":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    case "done":
      return [...tasks].sort((a, b) =>
        (b.completed_at ?? "").localeCompare(a.completed_at ?? ""),
      );
    case "skipped":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }
}

function overdueCountFor(tasks: Task[]): number {
  const today = todayIso();
  return tasks.filter((t) => t.scheduled_date && t.scheduled_date < today).length;
}

export function TaskBoard({ onOpenDetail }: Props) {
  const { board, loading } = useBoardTasks();

  const renderColumn = useCallback(
    (status: BoardStatus, label: string, items: Task[]) => {
      const sorted = sortFor(status, items);
      const overdue = status === "scheduled" ? overdueCountFor(items) : 0;

      return (
        <BoardColumn
          key={status}
          status={status}
          label={label}
          count={items.length}
          overdueCount={overdue}
        >
          {sorted.map((task, i) => {
            const showDivider =
              status === "scheduled" &&
              overdue > 0 &&
              i === overdue;
            return (
              <div key={task.id}>
                {showDivider && (
                  <hr className="border-border-subtle my-1.5" aria-label="overdue divider" />
                )}
                <BoardCard task={task} column={status} onOpen={onOpenDetail} />
              </div>
            );
          })}
        </BoardColumn>
      );
    },
    [onOpenDetail],
  );

  if (loading) {
    return <p className="text-text-dim text-sm italic">Loading board…</p>;
  }

  return (
    <div className="flex gap-3 overflow-x-auto pb-2">
      {COLUMN_ORDER.map(({ status, label }) =>
        renderColumn(status, label, board[status as keyof BoardTasks]),
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify typecheck**

Run: `cd frontend && npx tsc --noEmit -p .`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks): add TaskBoard shell with 6 columns and overdue sorting"
```

---

## Task 11: Frontend — wire `TaskBoard` into `/tasks` via `?view=board` URL param

**Files:**
- Modify: `frontend/src/pages/Tasks.tsx`

- [ ] **Step 1: Edit `Tasks.tsx`**

Edit `/Users/arampalli/code/misc/jarvis/frontend/src/pages/Tasks.tsx`. Replace the existing content entirely with:

```tsx
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { arrangeWeek, scheduleTask } from "../api/tasks";
import { DaySection } from "../components/DaySection";
import { TaskBoard } from "../components/TaskBoard";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { TasksViewTabs, type TasksView } from "../components/TasksViewTabs";
import { WeekStrip } from "../components/WeekStrip";
import { useBacklog } from "../hooks/useBacklog";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import type { ArrangementItem, Task } from "../types/api";

function getMonday(d: Date): Date {
  const day = d.getDay();
  const diff = d.getDate() - day + (day === 0 ? -6 : 1);
  return new Date(d.getFullYear(), d.getMonth(), diff);
}

const formatDate = formatLocalDate;

interface GhostCard {
  task: Task;
  reasoning: string;
  suggestedTime: string | null;
}

export default function Tasks() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view: TasksView = searchParams.get("view") === "board" ? "board" : "week";

  const monday = useMemo(() => getMonday(new Date()), []);
  const weekStart = formatDate(monday);
  const { tasks, loading, refresh } = useWeekTasks(weekStart);
  const { tasks: backlog, refresh: refreshBacklog } = useBacklog();
  const [detailTask, setDetailTask] = useState<Task | null>(null);
  const [arranging, setArranging] = useState(false);
  const [ghostsByDay, setGhostsByDay] = useState<Record<string, GhostCard[]>>({});

  const today = formatDate(new Date());

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const d = new Date(monday);
        d.setDate(d.getDate() + i);
        return formatDate(d);
      }),
    [monday],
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

  function refreshAll() {
    return Promise.all([refresh(), refreshBacklog()]);
  }

  function setView(v: TasksView) {
    const next = new URLSearchParams(searchParams);
    if (v === "board") next.set("view", "board");
    else next.delete("view");
    setSearchParams(next, { replace: true });
  }

  async function handleArrange() {
    setArranging(true);
    try {
      const response = await arrangeWeek(weekStart);
      const byId = new Map(backlog.map((t) => [t.id, t]));
      const grouped: Record<string, GhostCard[]> = {};
      for (const a of response.arrangements as ArrangementItem[]) {
        const task = byId.get(a.task_id);
        if (!task) continue;
        if (!grouped[a.suggested_date]) grouped[a.suggested_date] = [];
        grouped[a.suggested_date].push({
          task,
          reasoning: a.reasoning,
          suggestedTime: a.suggested_time,
        });
      }
      setGhostsByDay(grouped);
    } finally {
      setArranging(false);
    }
  }

  async function acceptGhost(ghost: GhostCard, date: string) {
    await scheduleTask(ghost.task.id, date, ghost.suggestedTime ?? undefined);
    setGhostsByDay((prev) => {
      const next = { ...prev };
      next[date] = (next[date] ?? []).filter((g) => g.task.id !== ghost.task.id);
      if (next[date].length === 0) delete next[date];
      return next;
    });
    await refreshAll();
  }

  function dismissGhost(ghost: GhostCard, date: string) {
    setGhostsByDay((prev) => {
      const next = { ...prev };
      next[date] = (next[date] ?? []).filter((g) => g.task.id !== ghost.task.id);
      if (next[date].length === 0) delete next[date];
      return next;
    });
  }

  async function acceptAllGhosts() {
    const entries = Object.entries(ghostsByDay);
    for (const [date, ghosts] of entries) {
      for (const g of ghosts) {
        await scheduleTask(g.task.id, date, g.suggestedTime ?? undefined);
      }
    }
    setGhostsByDay({});
    await refreshAll();
  }

  const weekEnd = new Date(monday);
  weekEnd.setDate(weekEnd.getDate() + 6);
  const headerRange = `${monday.toLocaleDateString("en-US", { month: "short", day: "numeric" })} – ${weekEnd.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`;

  const hasGhosts = Object.keys(ghostsByDay).length > 0;
  const isBoard = view === "board";

  return (
    <div>
      <div className="flex justify-between items-start mb-4">
        <div>
          <h1 className="font-serif text-[26px] font-normal tracking-tight">
            {isBoard ? "Task Board" : "This Week"}
          </h1>
          <p className="text-[13px] text-text-muted mt-1">
            {isBoard ? "All your tasks by status" : headerRange}
          </p>
        </div>
        <div className="flex gap-2.5">
          {!isBoard && (
            <button
              onClick={handleArrange}
              disabled={arranging}
              className="bg-transparent text-text-muted border border-border-default px-3.5 py-2 rounded-[5px] text-xs hover:bg-bg-chip disabled:opacity-50"
            >
              {arranging ? "Arranging…" : "Arrange my week"}
            </button>
          )}
          <button
            onClick={() => {
              if (isBoard) return;
              document
                .getElementById(`day-${today}`)
                ?.scrollIntoView({ behavior: "smooth" });
            }}
            className="bg-text-primary text-bg-page px-4 py-2 rounded-[5px] text-xs font-medium"
          >
            + Add
          </button>
        </div>
      </div>

      <TasksViewTabs value={view} onChange={setView} />

      {isBoard ? (
        <TaskBoard onOpenDetail={setDetailTask} />
      ) : (
        <>
          {hasGhosts && (
            <div className="mb-4 flex justify-end">
              <button
                onClick={acceptAllGhosts}
                className="bg-accent-gold text-white px-3 py-1.5 rounded text-xs font-medium"
              >
                Accept all
              </button>
            </div>
          )}

          <WeekStrip weekStart={monday} tasks={tasks} onDayClick={scrollToDay} />

          {loading ? (
            <p className="text-text-dim text-sm italic">Loading tasks…</p>
          ) : (
            days
              .filter(
                (d) =>
                  (tasksByDay[d]?.length ?? 0) > 0 ||
                  (ghostsByDay[d]?.length ?? 0) > 0 ||
                  d >= today,
              )
              .map((d) => (
                <DaySection
                  key={d}
                  date={d}
                  tasks={tasksByDay[d] ?? []}
                  ghosts={ghostsByDay[d] ?? []}
                  isToday={d === today}
                  onUpdate={refreshAll}
                  onOpenDetail={setDetailTask}
                  onAcceptGhost={(g) => acceptGhost(g, d)}
                  onDismissGhost={(g) => dismissGhost(g, d)}
                />
              ))
          )}
        </>
      )}

      {detailTask && (
        <TaskDetailModal
          task={detailTask}
          onClose={() => setDetailTask(null)}
          onUpdate={() => {
            refreshAll();
            // Board data refetches on next mount; for in-place refresh, the
            // board's internal hook re-runs when the modal closes & reopens.
          }}
        />
      )}
    </div>
  );
}

export type { GhostCard };
```

Note on board refresh: in Task 13 we wire `TaskBoard` to expose its refresh via context/prop; for now board refreshes only on remount / page reload. The `+ Add` button on Board view is a no-op-visual (the spec calls for a quick-add that creates with `status: "confirmed"`, but the current `InlineTaskInput` implementation posts from a day context) — full wiring deferred to Task 18.

- [ ] **Step 2: Smoke-test in the browser**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`
Open: `http://localhost:5173/tasks`
Expected:
- Week view shows as before.
- Tabs row visible on viewports ≥768px.
- Clicking "Board view" switches to six columns; URL becomes `?view=board`.
- Refreshing the page preserves the tab.
- Clicking a board card opens `TaskDetailModal`.

Stop the dev server after verifying.

- [ ] **Step 3: Run frontend tests to check for regressions**

Run: `cd frontend && npm test -- --run`
Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/Tasks.tsx
git commit -m "feat(tasks): mount TaskBoard at /tasks?view=board with tab switcher"
```

---

## Task 12: Frontend — make `BoardCard` draggable via `@dnd-kit`

**Files:**
- Modify: `frontend/src/components/BoardCard.tsx`

- [ ] **Step 1: Edit `BoardCard.tsx` to use `useDraggable`**

Replace the contents of `frontend/src/components/BoardCard.tsx` with:

```tsx
import { useDraggable } from "@dnd-kit/core";
import { CSS } from "@dnd-kit/utilities";
import type { BoardStatus, Task } from "../types/api";

interface Props {
  task: Task;
  column: BoardStatus;
  onOpen: (task: Task) => void;
}

function formatDate(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

export function BoardCard({ task, column, onOpen }: Props) {
  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: task.id,
      data: { task, fromColumn: column },
    });

  const today = new Date().toISOString().slice(0, 10);
  const isOverdue =
    column === "scheduled" &&
    task.scheduled_date !== null &&
    task.scheduled_date < today;

  const borderClass = isOverdue
    ? "border-l-2 border-l-accent-red"
    : task.priority <= 2
      ? "border-l-2 border-l-accent-red"
      : "";

  const style: React.CSSProperties = {
    transform: CSS.Translate.toString(transform),
    opacity: isDragging ? 0.4 : 1,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      data-task-id={task.id}
      className={`bg-bg-card border border-border-default rounded-lg p-2.5 mb-2 hover:border-border-focus transition-colors cursor-grab active:cursor-grabbing ${borderClass}`}
      onClick={(e) => {
        // Only open detail on plain clicks — dnd-kit filters out drags before
        // firing click, but guard against accidental clicks during drag.
        if (isDragging) return;
        // `e.detail` === 0 for synthetic keyboard activations; ignore those.
        if (e.detail === 0) return;
        onOpen(task);
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpen(task);
        }
      }}
    >
      <p className="text-[13px] leading-snug text-text-primary">{task.title}</p>

      <div className="flex flex-wrap gap-1.5 mt-1.5">
        <span className="text-[9px] uppercase tracking-wide px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
          P{task.priority}
        </span>
        {task.estimated_minutes && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-bg-chip text-text-muted">
            ~{task.estimated_minutes}m
          </span>
        )}
        {task.goal_id && (
          <span className="text-[9px] px-1.5 py-0.5 rounded-lg bg-accent-gold-pale text-accent-gold">
            ↳ goal
          </span>
        )}
      </div>

      {column === "scheduled" && task.scheduled_date && (
        <p
          className={`text-[10px] mt-1.5 ${
            isOverdue ? "text-accent-red font-medium" : "text-text-dim"
          }`}
        >
          {isOverdue ? "Overdue · " : ""}
          {formatDate(task.scheduled_date)}
        </p>
      )}

      {task.due_date && column !== "scheduled" && (
        <p className="text-[10px] text-text-dim mt-1.5">
          due {formatDate(task.due_date)}
        </p>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify typecheck**

Run: `cd frontend && npx tsc --noEmit -p .`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/BoardCard.tsx
git commit -m "feat(tasks): make BoardCard draggable via @dnd-kit"
```

---

## Task 13: Frontend — make `BoardColumn` droppable

**Files:**
- Modify: `frontend/src/components/BoardColumn.tsx`

- [ ] **Step 1: Edit `BoardColumn.tsx`**

Replace `frontend/src/components/BoardColumn.tsx` with:

```tsx
import { useDroppable } from "@dnd-kit/core";
import type { ReactNode } from "react";
import type { BoardStatus } from "../types/api";

interface Props {
  status: BoardStatus;
  label: string;
  count: number;
  overdueCount?: number;
  children: ReactNode;
}

export function BoardColumn({ status, label, count, overdueCount = 0, children }: Props) {
  const { setNodeRef, isOver, active } = useDroppable({
    id: status,
    data: { columnStatus: status },
  });

  const suffix = overdueCount > 0 ? ` (${overdueCount} overdue)` : "";

  const fromColumn = (active?.data?.current?.fromColumn ?? null) as BoardStatus | null;
  const isDragging = fromColumn !== null;
  // Pending review is illegal as a manual drop target.
  const illegal = status === "pending_review" && isDragging;
  // Pending review source restricts targets to backlog or skipped.
  const restrictedSource =
    fromColumn === "pending_review" && status !== "confirmed" && status !== "skipped";

  let dropClass = "border-border-subtle";
  if (isDragging && !illegal && !restrictedSource) {
    dropClass = isOver
      ? "border-accent-gold bg-accent-gold-pale/40 border-dashed"
      : "border-accent-gold-pale border-dashed";
  } else if (isDragging && (illegal || restrictedSource) && isOver) {
    dropClass = "border-accent-red border-dashed";
  }

  return (
    <div
      ref={setNodeRef}
      data-column={status}
      className={`flex flex-col w-[220px] shrink-0 bg-bg-rail border rounded-lg p-2.5 max-h-[calc(100vh-220px)] transition-colors ${dropClass}`}
    >
      <header className="flex justify-between items-baseline mb-2 px-1">
        <span className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          {label}
        </span>
        <span className="text-[10px] text-text-dim">
          {count}
          {suffix}
        </span>
      </header>

      <div className="flex-1 overflow-y-auto min-h-[40px]">
        {count === 0 ? (
          <p className="text-[11px] text-text-dim italic px-1 py-2">No tasks</p>
        ) : (
          children
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/BoardColumn.tsx
git commit -m "feat(tasks): make BoardColumn droppable with visual feedback"
```

---

## Task 14: Frontend — `TaskBoard` drop handling for simple statuses

**Files:**
- Modify: `frontend/src/components/TaskBoard.tsx`

This handles the "easy" drops: `confirmed`, `in_progress`, `done`, rejection of `pending_review`, and rejection of restricted transitions from `pending_review`. Scheduled and skipped drops are added in Tasks 15–16.

- [ ] **Step 1: Edit `TaskBoard.tsx`**

Replace `frontend/src/components/TaskBoard.tsx` with:

```tsx
import {
  DndContext,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { useCallback, useState } from "react";
import { updateTask } from "../api/tasks";
import { useBoardTasks } from "../hooks/useBoardTasks";
import type { BoardStatus, BoardTasks, Task } from "../types/api";
import { BoardCard } from "./BoardCard";
import { BoardColumn } from "./BoardColumn";

interface Props {
  onOpenDetail: (task: Task) => void;
}

const COLUMN_ORDER: { status: BoardStatus; label: string }[] = [
  { status: "pending_review", label: "Pending review" },
  { status: "confirmed", label: "Backlog" },
  { status: "scheduled", label: "Scheduled" },
  { status: "in_progress", label: "In progress" },
  { status: "done", label: "Done" },
  { status: "skipped", label: "Skipped" },
];

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function sortFor(status: BoardStatus, tasks: Task[]): Task[] {
  const today = todayIso();
  switch (status) {
    case "pending_review":
    case "confirmed":
      return [...tasks].sort(
        (a, b) =>
          a.priority - b.priority || b.created_at.localeCompare(a.created_at),
      );
    case "scheduled": {
      const overdue: Task[] = [];
      const upcoming: Task[] = [];
      for (const t of tasks) {
        if (t.scheduled_date && t.scheduled_date < today) overdue.push(t);
        else upcoming.push(t);
      }
      overdue.sort((a, b) =>
        (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? ""),
      );
      upcoming.sort((a, b) => {
        const byDate = (a.scheduled_date ?? "").localeCompare(b.scheduled_date ?? "");
        if (byDate !== 0) return byDate;
        return (a.scheduled_time ?? "").localeCompare(b.scheduled_time ?? "");
      });
      return [...overdue, ...upcoming];
    }
    case "in_progress":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    case "done":
      return [...tasks].sort((a, b) =>
        (b.completed_at ?? "").localeCompare(a.completed_at ?? ""),
      );
    case "skipped":
      return [...tasks].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }
}

function overdueCountFor(tasks: Task[]): number {
  const today = todayIso();
  return tasks.filter((t) => t.scheduled_date && t.scheduled_date < today).length;
}

function isAllowedTransition(from: BoardStatus, to: BoardStatus): boolean {
  if (to === "pending_review") return false; // never a manual target
  if (from === "pending_review" && to !== "confirmed" && to !== "skipped") {
    return false;
  }
  return true;
}

// Locally move a task between buckets in the board state. Used for optimistic
// updates. Returns a new BoardTasks object.
function moveLocally(
  board: BoardTasks,
  taskId: string,
  from: BoardStatus,
  to: BoardStatus,
  patch: Partial<Task> = {},
): BoardTasks {
  const found = board[from].find((t) => t.id === taskId);
  if (!found) return board;
  const next: BoardTasks = {
    pending_review: [...board.pending_review],
    confirmed: [...board.confirmed],
    scheduled: [...board.scheduled],
    in_progress: [...board.in_progress],
    done: [...board.done],
    skipped: [...board.skipped],
  };
  next[from] = next[from].filter((t) => t.id !== taskId);
  next[to] = [{ ...found, ...patch, status: to }, ...next[to]];
  return next;
}

export function TaskBoard({ onOpenDetail }: Props) {
  const { board, setBoard, loading, refresh } = useBoardTasks();
  const [rejectedId, setRejectedId] = useState<string | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  const flashRejected = useCallback((taskId: string) => {
    setRejectedId(taskId);
    window.setTimeout(() => setRejectedId((id) => (id === taskId ? null : id)), 600);
  }, []);

  const renderColumn = useCallback(
    (status: BoardStatus, label: string, items: Task[]) => {
      const sorted = sortFor(status, items);
      const overdue = status === "scheduled" ? overdueCountFor(items) : 0;

      return (
        <BoardColumn
          key={status}
          status={status}
          label={label}
          count={items.length}
          overdueCount={overdue}
        >
          {sorted.map((task, i) => {
            const showDivider =
              status === "scheduled" && overdue > 0 && i === overdue;
            return (
              <div
                key={task.id}
                className={
                  rejectedId === task.id ? "animate-pulse ring-1 ring-accent-red rounded-lg" : ""
                }
              >
                {showDivider && (
                  <hr
                    className="border-border-subtle my-1.5"
                    aria-label="overdue divider"
                  />
                )}
                <BoardCard task={task} column={status} onOpen={onOpenDetail} />
              </div>
            );
          })}
        </BoardColumn>
      );
    },
    [onOpenDetail, rejectedId],
  );

  async function handleDragEnd(event: DragEndEvent) {
    const over = event.over;
    const active = event.active;
    if (!over) return;

    const task = active.data.current?.task as Task | undefined;
    const fromColumn = active.data.current?.fromColumn as BoardStatus | undefined;
    const toColumn = over.data.current?.columnStatus as BoardStatus | undefined;
    if (!task || !fromColumn || !toColumn) return;
    if (fromColumn === toColumn) return;

    if (!isAllowedTransition(fromColumn, toColumn)) {
      flashRejected(task.id);
      return;
    }

    // Scheduled and skipped require extra input; wired in tasks 15–16.
    if (toColumn === "scheduled" || toColumn === "skipped") {
      flashRejected(task.id);
      return;
    }

    const patch: Partial<Task> = {};
    if (toColumn === "confirmed") {
      patch.scheduled_date = null;
      patch.scheduled_time = null;
    }

    // Optimistic local move
    const before = board;
    setBoard(moveLocally(board, task.id, fromColumn, toColumn, patch));

    try {
      await updateTask(task.id, { status: toColumn, ...patch });
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }

  if (loading) {
    return <p className="text-text-dim text-sm italic">Loading board…</p>;
  }

  return (
    <DndContext sensors={sensors} onDragEnd={handleDragEnd}>
      <div className="flex gap-3 overflow-x-auto pb-2">
        {COLUMN_ORDER.map(({ status, label }) =>
          renderColumn(status, label, board[status as keyof BoardTasks]),
        )}
      </div>
    </DndContext>
  );
}
```

Note: we deliberately flash-reject drops onto `scheduled` and `skipped` in this task. Tasks 15 and 16 replace those branches with popovers.

- [ ] **Step 2: Manual smoke test**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`

On `/tasks?view=board`:
- Drag a Backlog card onto In progress → card moves, server is patched.
- Drag a Backlog card onto Pending review → brief red flash on source card, card stays.
- Drag a Scheduled card onto Backlog → card moves; scheduled_date is cleared.
- Drag onto Done → card moves; `completed_at` is set server-side (visible if you reopen it via TaskDetailModal).

Stop dev server.

- [ ] **Step 3: Run frontend tests**

Run: `cd frontend && npm test -- --run`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks): wire drag-to-change-status for backlog/in-progress/done"
```

---

## Task 15: Frontend — `DatePickerPopover` + drop-to-Scheduled

**Files:**
- Create: `frontend/src/components/DatePickerPopover.tsx`
- Modify: `frontend/src/components/TaskBoard.tsx`

- [ ] **Step 1: Create `DatePickerPopover.tsx`**

Write to `frontend/src/components/DatePickerPopover.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";

interface Props {
  x: number;
  y: number;
  onConfirm: (isoDate: string) => void;
  onCancel: () => void;
}

function toIso(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function DatePickerPopover({ x, y, onConfirm, onCancel }: Props) {
  const [date, setDate] = useState<Date | null>(new Date());
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleMouseDown(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onCancel();
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onCancel();
    }
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [onCancel]);

  return (
    <div
      ref={ref}
      style={{ left: x, top: y }}
      className="fixed z-50 bg-bg-card border border-border-default rounded-md shadow-floating p-3"
    >
      <DatePicker
        selected={date}
        onChange={(d) => setDate(d)}
        inline
      />
      <div className="flex justify-end gap-2 mt-2">
        <button
          type="button"
          onClick={onCancel}
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          Cancel
        </button>
        <button
          type="button"
          disabled={!date}
          onClick={() => date && onConfirm(toIso(date))}
          className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs disabled:opacity-50"
        >
          Schedule
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Edit `TaskBoard.tsx` to use it**

Edit `frontend/src/components/TaskBoard.tsx`. Add imports near the top:

```tsx
import { scheduleTask } from "../api/tasks";
import { DatePickerPopover } from "./DatePickerPopover";
```

Add this state inside `TaskBoard`, next to `rejectedId`:

```tsx
const [datePicker, setDatePicker] = useState<{
  task: Task;
  fromColumn: BoardStatus;
  x: number;
  y: number;
} | null>(null);
```

Replace the block in `handleDragEnd`:

```tsx
    if (toColumn === "scheduled" || toColumn === "skipped") {
      flashRejected(task.id);
      return;
    }
```

with:

```tsx
    if (toColumn === "scheduled") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as { left: number; top: number } | null;
      setDatePicker({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }

    if (toColumn === "skipped") {
      flashRejected(task.id);
      return;
    }
```

Add this confirm handler inside `TaskBoard`, above the `return`:

```tsx
  async function confirmSchedule(isoDate: string) {
    if (!datePicker) return;
    const { task, fromColumn } = datePicker;
    const before = board;
    setBoard(
      moveLocally(board, task.id, fromColumn, "scheduled", {
        scheduled_date: isoDate,
        scheduled_time: null,
      }),
    );
    setDatePicker(null);
    try {
      await scheduleTask(task.id, isoDate);
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }
```

Render the popover inside the `DndContext`, right after the closing `</div>` of the flex row, still inside `DndContext`:

```tsx
      {datePicker && (
        <DatePickerPopover
          x={datePicker.x}
          y={datePicker.y}
          onConfirm={confirmSchedule}
          onCancel={() => setDatePicker(null)}
        />
      )}
```

- [ ] **Step 3: Smoke test**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`
On `/tasks?view=board`:
- Drag a Backlog card onto Scheduled → date picker popover opens at drop location.
- Pick a date → card moves to Scheduled column with the chosen date.
- Drag another card to Scheduled → press Esc → popover closes, card stays put.

Stop dev server.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/DatePickerPopover.tsx frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks): add DatePickerPopover for drop-to-scheduled"
```

---

## Task 16: Frontend — `SkipReasonPopover` + drop-to-Skipped

**Files:**
- Create: `frontend/src/components/SkipReasonPopover.tsx`
- Modify: `frontend/src/components/TaskBoard.tsx`

- [ ] **Step 1: Create `SkipReasonPopover.tsx`**

Write to `frontend/src/components/SkipReasonPopover.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";

interface Props {
  x: number;
  y: number;
  onConfirm: (reason: string | null) => void;
  onCancel: () => void;
}

export function SkipReasonPopover({ x, y, onConfirm, onCancel }: Props) {
  const [reason, setReason] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleMouseDown(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        onCancel();
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onCancel();
    }
    document.addEventListener("mousedown", handleMouseDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [onCancel]);

  return (
    <div
      ref={ref}
      style={{ left: x, top: y }}
      className="fixed z-50 bg-bg-card border border-border-default rounded-md shadow-floating p-3 w-[260px] space-y-2"
    >
      <label className="block text-[10px] uppercase tracking-wider text-text-dim">
        Skip reason (optional)
      </label>
      <input
        autoFocus
        type="text"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Why skip?"
        className="w-full border border-border-default rounded px-2 py-1 text-xs"
        onKeyDown={(e) => {
          if (e.key === "Enter") onConfirm(reason.trim() || null);
        }}
      />
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="border border-border-default text-text-muted px-3 py-1 rounded text-xs"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => onConfirm(reason.trim() || null)}
          className="bg-text-primary text-bg-page px-3 py-1 rounded text-xs"
        >
          Skip
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Edit `TaskBoard.tsx`**

Edit `frontend/src/components/TaskBoard.tsx`. Add to imports:

```tsx
import { skipTask } from "../api/tasks";
import { SkipReasonPopover } from "./SkipReasonPopover";
```

Add state below `datePicker`:

```tsx
const [skipPopover, setSkipPopover] = useState<{
  task: Task;
  fromColumn: BoardStatus;
  x: number;
  y: number;
} | null>(null);
```

Replace the earlier skip branch:

```tsx
    if (toColumn === "skipped") {
      flashRejected(task.id);
      return;
    }
```

with:

```tsx
    if (toColumn === "skipped") {
      const rect = (event.active.rect.current.translated ??
        event.active.rect.current.initial) as { left: number; top: number } | null;
      setSkipPopover({
        task,
        fromColumn,
        x: rect?.left ?? window.innerWidth / 2,
        y: rect?.top ?? window.innerHeight / 2,
      });
      return;
    }
```

Add the confirm handler near `confirmSchedule`:

```tsx
  async function confirmSkip(reason: string | null) {
    if (!skipPopover) return;
    const { task, fromColumn } = skipPopover;
    const before = board;
    setBoard(moveLocally(board, task.id, fromColumn, "skipped"));
    setSkipPopover(null);
    try {
      await skipTask(task.id, reason ?? undefined);
      await refresh();
    } catch {
      setBoard(before);
      flashRejected(task.id);
    }
  }
```

Render next to the date picker:

```tsx
      {skipPopover && (
        <SkipReasonPopover
          x={skipPopover.x}
          y={skipPopover.y}
          onConfirm={confirmSkip}
          onCancel={() => setSkipPopover(null)}
        />
      )}
```

- [ ] **Step 3: Smoke test**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`

On `/tasks?view=board`:
- Drag a Backlog card onto Skipped → reason popover opens.
- Type a reason → click "Skip" → card moves to Skipped column.
- Drag another → press Esc → no action.

Stop dev server.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/SkipReasonPopover.tsx frontend/src/components/TaskBoard.tsx
git commit -m "feat(tasks): add SkipReasonPopover for drop-to-skipped"
```

---

## Task 17: Frontend — `TaskBoard` tests

**Files:**
- Create: `frontend/src/__tests__/TaskBoard.test.tsx`

- [ ] **Step 1: Write tests**

Write to `frontend/src/__tests__/TaskBoard.test.tsx`:

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TaskBoard } from "../components/TaskBoard";
import type { BoardTasks, Task } from "../types/api";

vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  updateTask: vi.fn(),
  scheduleTask: vi.fn(),
  skipTask: vi.fn(),
}));

import { listBoardTasks } from "../api/tasks";

function makeTask(overrides: Partial<Task>): Task {
  return {
    id: "t-" + Math.random().toString(36).slice(2),
    user_id: "u1",
    title: "Task",
    description: null,
    priority: 3,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

const emptyBoard: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

beforeEach(() => {
  vi.mocked(listBoardTasks).mockReset();
});

describe("TaskBoard", () => {
  it("renders six column labels", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue(emptyBoard);
    render(<TaskBoard onOpenDetail={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText("Pending review")).toBeInTheDocument();
      expect(screen.getByText("Backlog")).toBeInTheDocument();
      expect(screen.getByText("Scheduled")).toBeInTheDocument();
      expect(screen.getByText("In progress")).toBeInTheDocument();
      expect(screen.getByText("Done")).toBeInTheDocument();
      expect(screen.getByText("Skipped")).toBeInTheDocument();
    });
  });

  it("shows overdue count in Scheduled column header", async () => {
    const overdue = makeTask({
      title: "Was due",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "Upcoming",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    vi.mocked(listBoardTasks).mockResolvedValue({
      ...emptyBoard,
      scheduled: [overdue, upcoming],
    });
    render(<TaskBoard onOpenDetail={vi.fn()} />);
    await screen.findByText("Was due");
    expect(screen.getByText(/2 \(1 overdue\)/)).toBeInTheDocument();
  });

  it("sorts overdue tasks to the top of the Scheduled column", async () => {
    const overdue = makeTask({
      title: "OVERDUE",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "UPCOMING",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    vi.mocked(listBoardTasks).mockResolvedValue({
      ...emptyBoard,
      scheduled: [upcoming, overdue],
    });
    render(<TaskBoard onOpenDetail={vi.fn()} />);
    await screen.findByText("OVERDUE");
    const all = screen.getAllByText(/OVERDUE|UPCOMING/);
    expect(all[0].textContent).toBe("OVERDUE");
    expect(all[1].textContent).toBe("UPCOMING");
  });

  it("renders 'No tasks' placeholder for empty columns", async () => {
    vi.mocked(listBoardTasks).mockResolvedValue(emptyBoard);
    render(<TaskBoard onOpenDetail={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getAllByText("No tasks").length).toBeGreaterThan(0);
    });
  });
});
```

- [ ] **Step 2: Run tests**

Run: `cd frontend && npm test -- --run src/__tests__/TaskBoard.test.tsx`
Expected: all 4 tests pass.

- [ ] **Step 3: Run full frontend test suite**

Run: `cd frontend && npm test -- --run`
Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/__tests__/TaskBoard.test.tsx
git commit -m "test(tasks): TaskBoard column rendering and overdue sort"
```

---

## Task 18: Frontend — Board view "+ Add" quick-add to backlog

**Files:**
- Modify: `frontend/src/pages/Tasks.tsx`

The spec (§ Part 1 "Header behavior per tab") says the "+ Add" button on Board view opens a quick-add that creates the task with `status: "confirmed"` (backlog). Current `InlineTaskInput` is day-scoped; we add a minimal board-quick-add that reuses `InlineTaskInput` without a `scheduledDate`, which via `createTask` → backend default produces `status: "confirmed"` (see `router.py:146-149`).

- [ ] **Step 1: Edit `Tasks.tsx`**

Edit `/Users/arampalli/code/misc/jarvis/frontend/src/pages/Tasks.tsx`. Add an import:

```tsx
import { InlineTaskInput } from "../components/InlineTaskInput";
```

Add a state hook near the other `useState`s:

```tsx
const [showBoardAdd, setShowBoardAdd] = useState(false);
```

Replace the `+ Add` button's `onClick`:

```tsx
          <button
            onClick={() => {
              if (isBoard) return;
              document
                .getElementById(`day-${today}`)
                ?.scrollIntoView({ behavior: "smooth" });
            }}
```

with:

```tsx
          <button
            onClick={() => {
              if (isBoard) {
                setShowBoardAdd(true);
                return;
              }
              document
                .getElementById(`day-${today}`)
                ?.scrollIntoView({ behavior: "smooth" });
            }}
```

Add a quick-add row right above `<TaskBoard />` in the `isBoard` branch:

```tsx
      {isBoard ? (
        <>
          {showBoardAdd && (
            <div className="mb-3">
              <InlineTaskInput
                onCreated={() => {
                  setShowBoardAdd(false);
                  // TaskBoard refetches on mount; force a re-render by toggling a
                  // nonce via URL is overkill — accept "close the input; user
                  // may need to navigate away and back to see the new card"
                  // behavior for now, or add a board-exposed refresh in a
                  // follow-up. The server write has happened; no data is lost.
                }}
              />
            </div>
          )}
          <TaskBoard onOpenDetail={setDetailTask} />
        </>
      ) : (
```

Make sure the closing `</>` fragment is in the matching place:

```tsx
        </>
      ) : (
        <>
          {hasGhosts && (
            ...
```

The existing `: (` branch stays the same.

- [ ] **Step 2: Smoke test**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`

On `/tasks?view=board`:
- Click "+ Add" → InlineTaskInput appears.
- Type a natural-language task → confirm → task created in backlog. (You may need to navigate away and back to see it in the Backlog column — see note in step 1.)

Stop dev server.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/Tasks.tsx
git commit -m "feat(tasks): + Add on board view opens quick-add to backlog"
```

---

## Task 19: Frontend — expose board refresh, make quick-add refresh the board

**Files:**
- Modify: `frontend/src/components/TaskBoard.tsx`
- Modify: `frontend/src/pages/Tasks.tsx`

Right now `TaskBoard` owns its own `useBoardTasks` internally — the parent can't trigger a refresh after the quick-add or after `TaskDetailModal` closes. Hoist the hook up and pass `board` + `refresh` as props.

- [ ] **Step 1: Edit `TaskBoard.tsx` to accept `board`, `setBoard`, `refresh` as props**

In `frontend/src/components/TaskBoard.tsx`:

Replace the `Props` interface:

```tsx
interface Props {
  onOpenDetail: (task: Task) => void;
}
```

with:

```tsx
interface Props {
  board: BoardTasks;
  setBoard: (b: BoardTasks) => void;
  loading: boolean;
  refresh: () => Promise<void>;
  onOpenDetail: (task: Task) => void;
}
```

Delete the `const { board, setBoard, loading, refresh } = useBoardTasks();` line inside `TaskBoard` and update the signature:

```tsx
export function TaskBoard({ board, setBoard, loading, refresh, onOpenDetail }: Props) {
```

Remove the now-unused `import { useBoardTasks } from "../hooks/useBoardTasks";`.

- [ ] **Step 2: Edit `Tasks.tsx` to own the board hook**

Edit `frontend/src/pages/Tasks.tsx`. Add the import:

```tsx
import { useBoardTasks } from "../hooks/useBoardTasks";
```

Add the hook near the other hooks:

```tsx
const {
  board,
  setBoard,
  loading: boardLoading,
  refresh: refreshBoard,
} = useBoardTasks();
```

Replace the `<TaskBoard onOpenDetail={setDetailTask} />` usage with:

```tsx
<TaskBoard
  board={board}
  setBoard={setBoard}
  loading={boardLoading}
  refresh={refreshBoard}
  onOpenDetail={setDetailTask}
/>
```

Update the quick-add `onCreated` to refresh the board:

```tsx
              <InlineTaskInput
                onCreated={() => {
                  setShowBoardAdd(false);
                  refreshBoard();
                }}
              />
```

Update `TaskDetailModal`'s `onUpdate` so changes from the modal also refresh the board when we're in board view:

```tsx
      {detailTask && (
        <TaskDetailModal
          task={detailTask}
          onClose={() => setDetailTask(null)}
          onUpdate={() => {
            refreshAll();
            refreshBoard();
          }}
        />
      )}
```

- [ ] **Step 3: Update `TaskBoard.test.tsx` for the new props**

Edit `frontend/src/__tests__/TaskBoard.test.tsx`. Remove the `listBoardTasks` mock and `await` lines. Replace the render helpers to pass props directly. Replace the file with:

```tsx
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskBoard } from "../components/TaskBoard";
import type { BoardTasks, Task } from "../types/api";

vi.mock("../api/tasks", () => ({
  listBoardTasks: vi.fn(),
  updateTask: vi.fn(),
  scheduleTask: vi.fn(),
  skipTask: vi.fn(),
}));

function makeTask(overrides: Partial<Task>): Task {
  return {
    id: "t-" + Math.random().toString(36).slice(2),
    user_id: "u1",
    title: "Task",
    description: null,
    priority: 3,
    status: "confirmed",
    due_date: null,
    goal_id: null,
    source_id: null,
    ai_reasoning: null,
    estimated_minutes: null,
    effort_level: null,
    effort_category: null,
    scheduled_date: null,
    scheduled_time: null,
    completed_at: null,
    deferred_count: 0,
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
    ...overrides,
  };
}

const emptyBoard: BoardTasks = {
  pending_review: [],
  confirmed: [],
  scheduled: [],
  in_progress: [],
  done: [],
  skipped: [],
};

function renderBoard(board: BoardTasks) {
  return render(
    <TaskBoard
      board={board}
      setBoard={vi.fn()}
      loading={false}
      refresh={vi.fn().mockResolvedValue(undefined)}
      onOpenDetail={vi.fn()}
    />,
  );
}

describe("TaskBoard", () => {
  it("renders six column labels", () => {
    renderBoard(emptyBoard);
    expect(screen.getByText("Pending review")).toBeInTheDocument();
    expect(screen.getByText("Backlog")).toBeInTheDocument();
    expect(screen.getByText("Scheduled")).toBeInTheDocument();
    expect(screen.getByText("In progress")).toBeInTheDocument();
    expect(screen.getByText("Done")).toBeInTheDocument();
    expect(screen.getByText("Skipped")).toBeInTheDocument();
  });

  it("shows overdue count in Scheduled column header", () => {
    const overdue = makeTask({
      title: "Was due",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "Upcoming",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    renderBoard({ ...emptyBoard, scheduled: [overdue, upcoming] });
    expect(screen.getByText(/2 \(1 overdue\)/)).toBeInTheDocument();
  });

  it("sorts overdue tasks to the top of the Scheduled column", () => {
    const overdue = makeTask({
      title: "OVERDUE",
      status: "scheduled",
      scheduled_date: "2000-01-01",
    });
    const upcoming = makeTask({
      title: "UPCOMING",
      status: "scheduled",
      scheduled_date: "2099-01-01",
    });
    renderBoard({ ...emptyBoard, scheduled: [upcoming, overdue] });
    const all = screen.getAllByText(/OVERDUE|UPCOMING/);
    expect(all[0].textContent).toBe("OVERDUE");
    expect(all[1].textContent).toBe("UPCOMING");
  });

  it("renders 'No tasks' placeholder for empty columns", () => {
    renderBoard(emptyBoard);
    expect(screen.getAllByText("No tasks").length).toBeGreaterThan(0);
  });
});
```

- [ ] **Step 4: Run tests**

Run: `cd frontend && npm test -- --run`
Expected: all tests pass.

- [ ] **Step 5: Manual smoke test**

Run: `cd /Users/arampalli/code/misc/jarvis && make dev`

On `/tasks?view=board`:
- Quick-add creates a task, backlog column updates without navigation.
- Opening `TaskDetailModal` and changing status, closing → board updates.
- Drag-drop still works.

Stop dev server.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/TaskBoard.tsx frontend/src/pages/Tasks.tsx frontend/src/__tests__/TaskBoard.test.tsx
git commit -m "refactor(tasks): hoist board hook into Tasks page for refresh coordination"
```

---

## Task 20: Verify & wrap up

- [ ] **Step 1: Run the full backend test suite**

Run: `cd backend && pytest -q`
Expected: all tests pass.

- [ ] **Step 2: Run the full frontend test suite**

Run: `cd frontend && npm test -- --run`
Expected: all tests pass.

- [ ] **Step 3: Lint**

Run: `cd /Users/arampalli/code/misc/jarvis && make lint`
Expected: no new errors introduced. (If existing lint errors pre-existed on `phase3/active-coaching`, don't fix them in this PR.)

- [ ] **Step 4: Manual acceptance walkthrough**

Run: `make dev`. Walk through the three scenarios from the spec § "Interaction walkthroughs":

1. **Triage AI-pending tasks** — if you have `pending_review` tasks, drag them to Backlog; try dragging one to Skipped (reason popover opens); try dragging one to Scheduled (rejected for pending_review source).
2. **Schedule a backlog task** — drag from Backlog to Scheduled; pick a date; card moves.
3. **Overdue treatment** — create a task with `scheduled_date` in the past, verify it sorts to the top of the Scheduled column with a red accent and "Overdue · …" label.

Stop dev server.

- [ ] **Step 5: Update TRACKING.md** (optional but encouraged)

Add a "Shipped" entry in `docs/TRACKING.md` for the task board. Follow the pattern of existing entries in § "Shipped milestones".

---

## Deviations from the spec

Called out explicitly:

- **Drag visual rotation:** the spec mentions "Lifted card rotates 2° + shadow"; we rely on dnd-kit's default transform + opacity fade. If a subtle rotation is desired later, add `rotate(2deg)` to the `style.transform` composition in `BoardCard`.
- **Rail content:** the spec § "Non-goals" notes the rail falls back to today's widget set if Spec C isn't in. This plan makes no rail changes — existing rail behavior applies.
- **"Drag from Pending review to Done blocked" explicit rejection flash:** covered by the generic illegal-transition flash; no special-casing beyond that.
