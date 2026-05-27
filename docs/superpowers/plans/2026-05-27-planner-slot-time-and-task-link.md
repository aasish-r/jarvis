# Planner Slot Time Editing + Searchable Task Linker — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow nudging start/end times in the slot-creation popover, and replace the scrolling-checkbox task linker in both popovers with a searchable combobox-and-chips picker that supports linking the same task to multiple slots.

**Architecture:** One new shared `TaskLinkPicker` component used by both `ManualSlotPopover` and `SlotEditor`, fed by a new `useOpenTasks` hook (TanStack Query against the existing `GET /api/tasks?status=open`). `ManualSlotPopover` gets two `<input type="time">` fields wired through the existing `compareTimes` validation. `SlotEditor` gains a `task_ids` field on its update payload — backend already accepts it.

**Tech Stack:** React 19, TypeScript strict, TanStack Query, Tailwind v4, Vitest + React Testing Library. No new deps.

**Spec:** `docs/superpowers/specs/2026-05-27-planner-slot-time-and-task-link-design.md`

---

## File Structure

| File | Responsibility | Status |
|------|----------------|--------|
| `frontend/src/api/tasks.ts` | Add `listOpenTasks()` thin wrapper. | Modify |
| `frontend/src/hooks/useOpenTasks.ts` | TanStack Query wrapper around `listOpenTasks()`, returns `PlannerTaskSummary[]`. | Create |
| `frontend/src/components/TaskLinkPicker.tsx` | Stateless picker: chips on top, search input, filtered dropdown. No data fetching. | Create |
| `frontend/src/components/ManualSlotPopover.tsx` | Replace read-only time text with two `<input type="time">`; replace checkbox list with `TaskLinkPicker`; pass `tasks` and `otherLinkedIds` through. | Modify |
| `frontend/src/components/SlotEditor.tsx` | Add `TaskLinkPicker` section; include `task_ids` and recomputed `effort_category` in update payload. | Modify |
| `frontend/src/components/TimeGrid.tsx` | Source `tasks` from `useOpenTasks` instead of just `unscheduledTasks`; compute `otherLinkedIds` from scheduled blocks; pass both to popovers. | Modify |
| `frontend/src/__tests__/components/TaskLinkPicker.test.tsx` | Unit tests for picker. | Create |
| `frontend/src/__tests__/components/SlotEditor.test.tsx` | Add task-linking tests. | Modify |
| `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx` | Add time-editing test cases. | Modify |
| `frontend/src/__tests__/hooks/useOpenTasks.test.tsx` | Hook test (fetch + cache). | Create |

The picker is intentionally **stateless** — it takes `tasks`, `selectedIds`, `otherLinkedIds`, and `onChange`. The hook is consumed at the `TimeGrid` level (one fetch per planner mount) and passed down. This keeps `TaskLinkPicker` trivial to unit-test and lets both popovers reuse the same data.

---

## Task 1: Add `listOpenTasks` to the tasks API module

**Files:**
- Modify: `frontend/src/api/tasks.ts`

`api/tasks.ts` already wraps several `/tasks/*` endpoints. The picker needs the broader `GET /api/tasks?status=open` route, which is not yet wrapped.

- [ ] **Step 1: Add the wrapper function**

Open `frontend/src/api/tasks.ts`. After `listBacklog` (around line 17), add:

```ts
export async function listOpenTasks(): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks", { params: { status: "open" } });
  return res.data;
}
```

- [ ] **Step 2: Verify it compiles**

Run from repo root: `cd frontend && npx tsc --noEmit`
Expected: exit 0 (no errors).

- [ ] **Step 3: Commit**

```bash
git add frontend/src/api/tasks.ts
git commit -m "feat(planner): add listOpenTasks API wrapper"
```

---

## Task 2: Add the `useOpenTasks` hook

**Files:**
- Create: `frontend/src/hooks/useOpenTasks.ts`
- Test: `frontend/src/__tests__/hooks/useOpenTasks.test.tsx`

The hook returns tasks shaped as `PlannerTaskSummary` so `TaskLinkPicker` can stay decoupled from the full `Task` type.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/__tests__/hooks/useOpenTasks.test.tsx`:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { useOpenTasks } from "../../hooks/useOpenTasks";

vi.mock("../../api/tasks", () => ({
  listOpenTasks: vi.fn(async () => [
    {
      id: "task-1",
      user_id: "u",
      title: "Refactor planner",
      description: null,
      priority: 2,
      status: "open",
      due_date: null,
      goal_id: null,
      source_id: null,
      ai_reasoning: null,
      estimated_minutes: 45,
      effort_level: null,
      effort_category: "deep_work",
      scheduled_date: null,
      scheduled_time: null,
      completed_at: null,
      deferred_count: 0,
      comment_count: 0,
      created_at: "",
      updated_at: "",
    },
  ]),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useOpenTasks", () => {
  it("returns open tasks shaped as PlannerTaskSummary", async () => {
    const { result } = renderHook(() => useOpenTasks(), { wrapper });

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.tasks).toEqual([
      {
        id: "task-1",
        title: "Refactor planner",
        priority: 2,
        effort_category: "deep_work",
        goal_id: null,
        due_date: null,
        estimated_minutes: 45,
        completed_at: null,
      },
    ]);
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/hooks/useOpenTasks.test.tsx`
Expected: FAIL — `Cannot find module '../../hooks/useOpenTasks'`.

- [ ] **Step 3: Implement the hook**

Create `frontend/src/hooks/useOpenTasks.ts`:

```ts
import { useQuery } from "@tanstack/react-query";
import { listOpenTasks } from "../api/tasks";
import type { PlannerTaskSummary, Task } from "../types/api";

function toSummary(task: Task): PlannerTaskSummary {
  return {
    id: task.id,
    title: task.title,
    priority: task.priority,
    effort_category: task.effort_category,
    goal_id: task.goal_id,
    due_date: task.due_date,
    estimated_minutes: task.estimated_minutes,
    completed_at: task.completed_at,
  };
}

export function useOpenTasks(): {
  tasks: PlannerTaskSummary[];
  loading: boolean;
  error: Error | null;
} {
  const { data, isLoading, error } = useQuery<Task[]>({
    queryKey: ["openTasks"],
    queryFn: listOpenTasks,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  return {
    tasks: data ? data.map(toSummary) : [],
    loading: isLoading,
    error: (error as Error | null) ?? null,
  };
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd frontend && npm test -- --run src/__tests__/hooks/useOpenTasks.test.tsx`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/hooks/useOpenTasks.ts frontend/src/__tests__/hooks/useOpenTasks.test.tsx
git commit -m "feat(planner): add useOpenTasks hook"
```

---

## Task 3: Build `TaskLinkPicker` — empty state and dropdown

Stateless component. Test-first, building behavior incrementally.

**Files:**
- Create: `frontend/src/components/TaskLinkPicker.tsx`
- Test: `frontend/src/__tests__/components/TaskLinkPicker.test.tsx`

- [ ] **Step 1: Write the failing test for empty selection + filtered dropdown**

Create `frontend/src/__tests__/components/TaskLinkPicker.test.tsx`:

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { TaskLinkPicker } from "../../components/TaskLinkPicker";
import type { PlannerTaskSummary } from "../../types/api";

function makeTask(
  overrides: Partial<PlannerTaskSummary> & { id: string; title: string },
): PlannerTaskSummary {
  return {
    priority: 3,
    effort_category: null,
    goal_id: null,
    due_date: null,
    estimated_minutes: null,
    completed_at: null,
    ...overrides,
  };
}

const TASKS: PlannerTaskSummary[] = [
  makeTask({ id: "t1", title: "Refactor migration script", priority: 2 }),
  makeTask({ id: "t2", title: "Refactor calendar grid", priority: 3 }),
  makeTask({ id: "t3", title: "Refresh prod backups", priority: 1 }),
  makeTask({ id: "t4", title: "Write changelog", priority: 4 }),
];

describe("TaskLinkPicker", () => {
  it("filters dropdown by case-insensitive title substring", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "ref" },
    });

    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
    expect(screen.getByText("Refactor calendar grid")).toBeInTheDocument();
    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();
    expect(screen.queryByText("Write changelog")).not.toBeInTheDocument();
  });

  it("shows top tasks (by priority) when search is empty", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    // priority 1 = highest. All four shown (cap is 6, we have 4).
    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();
    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
  });

  it("shows 'No tasks match' when search yields nothing", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "zzz" },
    });

    expect(screen.getByText("No tasks match")).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskLinkPicker.test.tsx`
Expected: FAIL — `Cannot find module`.

- [ ] **Step 3: Implement the picker (search + dropdown only, no chips yet)**

Create `frontend/src/components/TaskLinkPicker.tsx`:

```tsx
import { useMemo, useState } from "react";
import type { PlannerTaskSummary } from "../types/api";

interface TaskLinkPickerProps {
  tasks: PlannerTaskSummary[];
  selectedIds: string[];
  onChange: (ids: string[]) => void;
  otherLinkedIds?: Set<string>;
}

const DROPDOWN_CAP = 6;

function rank(task: PlannerTaskSummary): number {
  // Lower priority number = higher importance.
  return task.priority;
}

export function TaskLinkPicker({
  tasks,
  selectedIds,
  onChange,
  otherLinkedIds,
}: TaskLinkPickerProps) {
  const [query, setQuery] = useState("");

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);

  const candidates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = tasks.filter((task) => {
      if (selectedSet.has(task.id)) return false;
      if (!q) return true;
      return task.title.toLowerCase().includes(q);
    });
    filtered.sort((a, b) => rank(a) - rank(b));
    return filtered.slice(0, DROPDOWN_CAP);
  }, [tasks, query, selectedSet]);

  const addTask = (id: string) => {
    onChange([...selectedIds, id]);
    setQuery("");
  };

  return (
    <div>
      <p className="mb-1 text-[10px] font-medium text-text-muted">Link tasks</p>

      <input
        type="text"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search tasks…"
        className="w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
        aria-label="Search tasks"
      />

      <div className="mt-1 max-h-32 overflow-y-auto rounded border border-border-subtle bg-bg-page">
        {candidates.length === 0 ? (
          <p className="px-2 py-1.5 text-[11px] text-text-dim">No tasks match</p>
        ) : (
          candidates.map((task) => {
            const linkedElsewhere = otherLinkedIds?.has(task.id) ?? false;
            return (
              <button
                key={task.id}
                type="button"
                onClick={() => addTask(task.id)}
                className="flex w-full items-center gap-2 px-2 py-1 text-left text-[11px] text-text-primary hover:bg-bg-chip"
              >
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
                {linkedElsewhere && (
                  <span className="shrink-0 text-[9px] text-text-dim">
                    linked elsewhere
                  </span>
                )}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskLinkPicker.test.tsx`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/TaskLinkPicker.tsx frontend/src/__tests__/components/TaskLinkPicker.test.tsx
git commit -m "feat(planner): add searchable TaskLinkPicker (dropdown)"
```

---

## Task 4: Add chip rendering and selection callbacks to `TaskLinkPicker`

**Files:**
- Modify: `frontend/src/components/TaskLinkPicker.tsx`
- Modify: `frontend/src/__tests__/components/TaskLinkPicker.test.tsx`

- [ ] **Step 1: Add the failing chip tests**

In `frontend/src/__tests__/components/TaskLinkPicker.test.tsx`, append inside the `describe("TaskLinkPicker", ...)`:

```tsx
  it("renders selected tasks as chips and fires onChange when removing a chip", () => {
    const handleChange = vi.fn();

    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={["t1", "t3"]}
        onChange={handleChange}
      />,
    );

    expect(screen.getByText("Refactor migration script")).toBeInTheDocument();
    expect(screen.getByText("Refresh prod backups")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Unlink Refactor migration script" }),
    );

    expect(handleChange).toHaveBeenCalledWith(["t3"]);
  });

  it("adds a task to the chip row when a dropdown row is clicked", () => {
    const handleChange = vi.fn();

    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={handleChange}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Refactor calendar grid/ }),
    );

    expect(handleChange).toHaveBeenCalledWith(["t2"]);
  });

  it("hides already-selected tasks from the dropdown", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={["t1"]}
        onChange={vi.fn()}
      />,
    );

    expect(screen.queryAllByText("Refactor migration script")).toHaveLength(1);
    // The single occurrence is the chip, not the dropdown row.
    expect(
      screen.getByRole("button", { name: "Unlink Refactor migration script" }),
    ).toBeInTheDocument();
  });

  it("marks tasks linked to other slots with 'linked elsewhere'", () => {
    render(
      <TaskLinkPicker
        tasks={TASKS}
        selectedIds={[]}
        onChange={vi.fn()}
        otherLinkedIds={new Set(["t2"])}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Search tasks…"), {
      target: { value: "calendar" },
    });

    expect(screen.getByText("linked elsewhere")).toBeInTheDocument();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskLinkPicker.test.tsx`
Expected: FAIL on the new tests (chip role-name lookups not found).

- [ ] **Step 3: Add chip rendering and removal**

Update `frontend/src/components/TaskLinkPicker.tsx` to render chips above the search input. Replace the entire return block with:

```tsx
  const selectedTasks = useMemo(
    () =>
      selectedIds
        .map((id) => tasks.find((t) => t.id === id))
        .filter((t): t is PlannerTaskSummary => Boolean(t)),
    [selectedIds, tasks],
  );

  const removeTask = (id: string) => {
    onChange(selectedIds.filter((existing) => existing !== id));
  };

  return (
    <div>
      <p className="mb-1 text-[10px] font-medium text-text-muted">Link tasks</p>

      {selectedTasks.length > 0 && (
        <div className="mb-1 flex flex-wrap gap-1">
          {selectedTasks.map((task) => (
            <span
              key={task.id}
              className="inline-flex items-center gap-1 rounded-full bg-bg-chip px-2 py-0.5 text-[10px] text-text-primary"
            >
              <span className="max-w-[140px] truncate">{task.title}</span>
              <button
                type="button"
                onClick={() => removeTask(task.id)}
                className="text-text-dim hover:text-accent-red"
                aria-label={`Unlink ${task.title}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <input
        type="text"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search tasks…"
        className="w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
        aria-label="Search tasks"
      />

      <div className="mt-1 max-h-32 overflow-y-auto rounded border border-border-subtle bg-bg-page">
        {candidates.length === 0 ? (
          <p className="px-2 py-1.5 text-[11px] text-text-dim">No tasks match</p>
        ) : (
          candidates.map((task) => {
            const linkedElsewhere = otherLinkedIds?.has(task.id) ?? false;
            return (
              <button
                key={task.id}
                type="button"
                onClick={() => addTask(task.id)}
                className="flex w-full items-center gap-2 px-2 py-1 text-left text-[11px] text-text-primary hover:bg-bg-chip"
              >
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
                {linkedElsewhere && (
                  <span className="shrink-0 text-[9px] text-text-dim">
                    linked elsewhere
                  </span>
                )}
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
```

(Keep the existing imports, props interface, `DROPDOWN_CAP`, `rank`, and the `useState`/`useMemo` for `selectedSet` + `candidates` and the `addTask` helper above this block.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npm test -- --run src/__tests__/components/TaskLinkPicker.test.tsx`
Expected: PASS (7 tests total).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/TaskLinkPicker.tsx frontend/src/__tests__/components/TaskLinkPicker.test.tsx
git commit -m "feat(planner): TaskLinkPicker chip rendering + multi-link badge"
```

---

## Task 5: Add editable start/end time inputs to `ManualSlotPopover`

**Files:**
- Modify: `frontend/src/components/ManualSlotPopover.tsx`
- Modify: `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`

- [ ] **Step 1: Write the failing test for editing times before submit**

Append to `describe("TimeGrid manual slot creation", ...)` in `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`:

```tsx
  it("lets the user nudge the start/end times before saving", () => {
    const onCreateSlot = vi.fn();

    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
          unscheduledTasks={[task]}
          onCreateSlot={onCreateSlot}
        />
      </DndContext>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("09:30 to 10:00"));
    fireEvent.pointerUp(screen.getByLabelText("09:30 to 10:00"));

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Deep work" },
    });
    fireEvent.change(screen.getByLabelText("Start time"), {
      target: { value: "09:15" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "10:45" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(onCreateSlot).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Deep work",
        starts_at: "2026-05-28T09:15:00",
        ends_at: "2026-05-28T10:45:00",
      }),
    );
  });

  it("blocks creation when end time is not after start time", () => {
    const onCreateSlot = vi.fn();

    render(
      <DndContext>
        <TimeGrid
          scheduledBlocks={[]}
          gcalEvents={[]}
          selectedDate="2026-05-28"
          unscheduledTasks={[task]}
          onCreateSlot={onCreateSlot}
        />
      </DndContext>,
    );

    fireEvent.pointerDown(screen.getByLabelText("09:00 to 09:30"));
    fireEvent.pointerEnter(screen.getByLabelText("09:30 to 10:00"));
    fireEvent.pointerUp(screen.getByLabelText("09:30 to 10:00"));

    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Bad slot" },
    });
    fireEvent.change(screen.getByLabelText("End time"), {
      target: { value: "08:00" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create slot" }));

    expect(
      screen.getByText("End time must be after start time."),
    ).toBeInTheDocument();
    expect(onCreateSlot).not.toHaveBeenCalled();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/components/TimeGridManualSlot.test.tsx`
Expected: FAIL — `Start time` label not found.

- [ ] **Step 3: Add time inputs and validation to `ManualSlotPopover`**

Replace `frontend/src/components/ManualSlotPopover.tsx` with:

```tsx
import { useState, type FormEvent } from "react";
import {
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import type {
  PlannerTaskSummary,
  SlotCreateRequest,
} from "../types/api";

type BlockType = SlotCreateRequest["block_type"];

interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: PlannerTaskSummary[];
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}

const BLOCK_TYPES: { value: BlockType; label: string }[] = [
  { value: "focus", label: "Focus" },
  { value: "personal", label: "Personal" },
  { value: "break", label: "Break" },
  { value: "task", label: "Task" },
];

export function ManualSlotPopover({
  selectedDate,
  startTime: initialStartTime,
  endTime: initialEndTime,
  tasks,
  onCreate,
  onClose,
}: Props) {
  const [title, setTitle] = useState("");
  const [startTime, setStartTime] = useState(initialStartTime);
  const [endTime, setEndTime] = useState(initialEndTime);
  const [blockType, setBlockType] = useState<BlockType>("focus");
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const selectedTasks = tasks.filter((task) => selectedTaskIds.includes(task.id));
  const effortCategory =
    selectedTasks.find((task) => task.effort_category)?.effort_category ?? null;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const normalizedTitle = normalizeSlotTitle(title);
    if (!normalizedTitle) {
      setError("Name this slot before saving.");
      return;
    }
    if (compareTimes(startTime, endTime) >= 0) {
      setError("End time must be after start time.");
      return;
    }

    onCreate({
      title: normalizedTitle,
      block_type: blockType,
      source: "manual",
      starts_at: buildDateTime(selectedDate, startTime),
      ends_at: buildDateTime(selectedDate, endTime),
      task_ids: selectedTaskIds,
      effort_category: effortCategory as SlotCreateRequest["effort_category"],
    });
    onClose();
  };

  return (
    <form
      onSubmit={handleSubmit}
      onClick={(event) => event.stopPropagation()}
      onPointerDown={(event) => event.stopPropagation()}
      className="absolute z-40 rounded-lg border border-border-default bg-bg-card p-3 shadow-lg"
      style={{ top: 0, left: 60, width: 280 }}
      aria-label={`Create slot at ${initialStartTime}`}
    >
      <div className="mb-2 flex items-center justify-between">
        <p className="text-[11px] font-medium text-text-primary">New slot</p>
        <button
          type="button"
          onClick={onClose}
          className="rounded px-1.5 py-0.5 text-[11px] text-text-dim hover:text-text-primary"
          aria-label="Close manual slot form"
        >
          ×
        </button>
      </div>

      <label className="mb-2 block text-[10px] font-medium text-text-muted">
        Slot title
        <input
          value={title}
          onChange={(event) => {
            setTitle(event.target.value);
            setError(null);
          }}
          className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          placeholder="Deep work, commute, dinner..."
        />
      </label>

      <div className="mb-2 grid grid-cols-2 gap-2">
        <label className="block text-[10px] font-medium text-text-muted">
          Start time
          <input
            type="time"
            value={startTime}
            onChange={(event) => {
              setStartTime(event.target.value);
              setError(null);
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          />
        </label>
        <label className="block text-[10px] font-medium text-text-muted">
          End time
          <input
            type="time"
            value={endTime}
            onChange={(event) => {
              setEndTime(event.target.value);
              setError(null);
            }}
            className="mt-1 w-full rounded border border-border-default bg-bg-page px-2 py-1.5 text-[12px] text-text-primary outline-none focus:border-accent-gold"
          />
        </label>
      </div>

      <div className="mb-2">
        <p className="mb-1 text-[10px] font-medium text-text-muted">Type</p>
        <div className="grid grid-cols-2 gap-1">
          {BLOCK_TYPES.map((type) => (
            <button
              key={type.value}
              type="button"
              onClick={() => setBlockType(type.value)}
              className={`rounded border px-2 py-1 text-[10px] transition-colors ${
                blockType === type.value
                  ? "border-accent-gold bg-accent-gold text-white"
                  : "border-border-default bg-bg-page text-text-primary hover:border-accent-gold-pale"
              }`}
              aria-pressed={blockType === type.value}
            >
              {type.label}
            </button>
          ))}
        </div>
      </div>

      {/* Task linking is added in Task 6. */}
      {tasks.length > 0 && (
        <div className="mb-3">
          <p className="mb-1 text-[10px] font-medium text-text-muted">
            Link tasks
          </p>
          <div className="max-h-28 space-y-1 overflow-y-auto rounded border border-border-subtle bg-bg-page p-1">
            {tasks.map((task) => (
              <label
                key={task.id}
                className="flex cursor-pointer items-start gap-2 rounded px-1.5 py-1 text-[11px] text-text-primary hover:bg-bg-chip"
              >
                <input
                  type="checkbox"
                  checked={selectedTaskIds.includes(task.id)}
                  onChange={() =>
                    setSelectedTaskIds((current) =>
                      current.includes(task.id)
                        ? current.filter((id) => id !== task.id)
                        : [...current, task.id],
                    )
                  }
                  className="mt-0.5"
                  aria-label={`Link ${task.title}`}
                />
                <span className="min-w-0 flex-1 truncate">{task.title}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {error && <p className="mb-2 text-[10px] text-accent-red">{error}</p>}

      <button
        type="submit"
        className="w-full rounded bg-accent-gold px-3 py-1.5 text-[11px] font-medium text-white hover:bg-accent-gold-dark"
      >
        Create slot
      </button>
    </form>
  );
}
```

(The temporary checkbox-list block stays in place until Task 6 swaps it for `TaskLinkPicker`. Keeping it now means the existing test that checks "Link Write launch notes" still passes.)

- [ ] **Step 4: Run the manual slot tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/TimeGridManualSlot.test.tsx`
Expected: PASS — 4 tests (the 2 originals plus the 2 new ones).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/ManualSlotPopover.tsx frontend/src/__tests__/components/TimeGridManualSlot.test.tsx
git commit -m "feat(planner): editable start/end times in ManualSlotPopover"
```

---

## Task 6: Wire `TaskLinkPicker` into `ManualSlotPopover`

**Files:**
- Modify: `frontend/src/components/ManualSlotPopover.tsx`
- Modify: `frontend/src/components/TimeGrid.tsx`
- Modify: `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`

The picker needs the open-tasks list, sourced from `useOpenTasks` at `TimeGrid` level. We also pass `otherLinkedIds` so the "linked elsewhere" hint works.

- [ ] **Step 1: Update the existing test to drive the popover via the new picker**

In `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`, replace the assertion in the **first** test (`creates a focus slot from an empty grid row with a linked task`) so it links via search instead of checkbox:

Replace this block:

```tsx
    fireEvent.click(screen.getByLabelText("Link Write launch notes"));
```

with:

```tsx
    fireEvent.click(
      screen.getByRole("button", { name: /Write launch notes/ }),
    );
```

The matcher works because `TaskLinkPicker` renders dropdown rows as `<button>` elements with the task title as accessible name.

- [ ] **Step 2: Add `tasks` prop wiring + `otherLinkedIds` prop to `ManualSlotPopover`**

Update `frontend/src/components/ManualSlotPopover.tsx`. Replace the `interface Props` and the checkbox-list block.

Change the props interface:

```tsx
import { TaskLinkPicker } from "./TaskLinkPicker";

interface Props {
  selectedDate: string;
  startTime: string;
  endTime: string;
  tasks: PlannerTaskSummary[];
  otherLinkedIds?: Set<string>;
  onCreate: (data: SlotCreateRequest) => void;
  onClose: () => void;
}
```

Update the function signature to destructure `otherLinkedIds`:

```tsx
export function ManualSlotPopover({
  selectedDate,
  startTime: initialStartTime,
  endTime: initialEndTime,
  tasks,
  otherLinkedIds,
  onCreate,
  onClose,
}: Props) {
```

Replace the checkbox-list block (the `{tasks.length > 0 && ( ... )}` block from Task 5) with:

```tsx
      {tasks.length > 0 && (
        <div className="mb-3">
          <TaskLinkPicker
            tasks={tasks}
            selectedIds={selectedTaskIds}
            onChange={setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>
      )}
```

- [ ] **Step 3: Source open tasks at the `TimeGrid` level and pass them down**

Open `frontend/src/components/TimeGrid.tsx`. At the top, add the hook import:

```tsx
import { useOpenTasks } from "../hooks/useOpenTasks";
```

Inside the `TimeGrid` function (near the top of the component body), add:

```tsx
  const { tasks: openTasks } = useOpenTasks();
  const otherLinkedIds = useMemo(() => {
    const ids = new Set<string>();
    scheduledBlocks.forEach((block) => {
      block.tasks.forEach((task) => ids.add(task.id));
    });
    return ids;
  }, [scheduledBlocks]);
```

(If `useMemo` is not yet imported, add it to the existing `react` import.)

Update the `<ManualSlotPopover ... />` call site (around line 178). Change `tasks={unscheduledTasks}` to `tasks={openTasks.length > 0 ? openTasks : unscheduledTasks}` and add `otherLinkedIds={otherLinkedIds}`:

```tsx
                  <ManualSlotPopover
                    selectedDate={selectedDate}
                    startTime={time}
                    endTime={activeCreateDraft.endTime}
                    tasks={openTasks.length > 0 ? openTasks : unscheduledTasks}
                    otherLinkedIds={otherLinkedIds}
                    onCreate={onCreateSlot}
                    onClose={() => setActiveCreateDraft(null)}
                  />
```

The `openTasks.length > 0 ? openTasks : unscheduledTasks` fallback makes the test (which doesn't mount a `QueryClientProvider` in `TimeGridManualSlot.test.tsx`) keep working with `unscheduledTasks` until we update it. That fallback is removed in Step 4.

- [ ] **Step 4: Wrap the manual-slot test in a `QueryClientProvider` and remove the fallback**

In `frontend/src/__tests__/components/TimeGridManualSlot.test.tsx`, add at the top of the imports:

```tsx
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
```

Add a mock for `useOpenTasks` near the top of the file (after the `matchMedia` block):

```tsx
vi.mock("../../hooks/useOpenTasks", () => ({
  useOpenTasks: () => ({ tasks: [task], loading: false, error: null }),
}));
```

Wrap each `render(<DndContext>...)` in a `<QueryClientProvider>`:

```tsx
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

// inside each it(...)
    render(
      <QueryClientProvider client={queryClient}>
        <DndContext>
          <TimeGrid ... />
        </DndContext>
      </QueryClientProvider>,
    );
```

Then remove the fallback in `TimeGrid.tsx` — change `tasks={openTasks.length > 0 ? openTasks : unscheduledTasks}` back to `tasks={openTasks}`.

- [ ] **Step 5: Run the manual slot tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/TimeGridManualSlot.test.tsx`
Expected: PASS — 4 tests, all going through `TaskLinkPicker`.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/ManualSlotPopover.tsx frontend/src/components/TimeGrid.tsx frontend/src/__tests__/components/TimeGridManualSlot.test.tsx
git commit -m "feat(planner): wire TaskLinkPicker into ManualSlotPopover"
```

---

## Task 7: Add task linking to `SlotEditor`

**Files:**
- Modify: `frontend/src/components/SlotEditor.tsx`
- Modify: `frontend/src/components/GridBlock.tsx`
- Modify: `frontend/src/components/TimeGrid.tsx`
- Modify: `frontend/src/__tests__/components/SlotEditor.test.tsx`

`GridBlock` instantiates `SlotEditor` (line 282), so it needs new props (`tasks`, `otherLinkedIds`) plumbed in. `TimeGrid` already has both — just forward them.

- [ ] **Step 1: Write the failing tests for task linking on edit**

In `frontend/src/__tests__/components/SlotEditor.test.tsx`, append inside the `describe("SlotEditor", ...)`:

```tsx
  it("preselects linked tasks as chips and keeps existing on save", () => {
    const onUpdate = vi.fn();
    const linkedTask = {
      id: "task-9",
      title: "Refactor slots",
      priority: 2,
      effort_category: "deep_work" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 30,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ tasks: [linkedTask] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        tasks={[linkedTask]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Unlink Refactor slots" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({ task_ids: ["task-9"] }),
    );
  });

  it("derives effort_category from the first selected task", () => {
    const onUpdate = vi.fn();
    const newTask = {
      id: "task-42",
      title: "Run errands",
      priority: 3,
      effort_category: "errand" as const,
      goal_id: null,
      due_date: null,
      estimated_minutes: 20,
      completed_at: null,
    };

    render(
      <SlotEditor
        block={makeBlock({ block_type: "task", tasks: [] })}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        tasks={[newTask]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Run errands/ }));
    fireEvent.change(screen.getByLabelText("Slot title"), {
      target: { value: "Errands" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onUpdate).toHaveBeenCalledWith(
      "slot-1",
      expect.objectContaining({
        task_ids: ["task-42"],
        effort_category: "errand",
      }),
    );
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npm test -- --run src/__tests__/components/SlotEditor.test.tsx`
Expected: FAIL — `tasks` prop not accepted; chip role-name lookup fails.

- [ ] **Step 3: Add `tasks` and `otherLinkedIds` props to `SlotEditor`**

In `frontend/src/components/SlotEditor.tsx`, update imports:

```tsx
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  buildDateTime,
  compareTimes,
  normalizeSlotTitle,
} from "../lib/plannerSlots";
import type {
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotUpdateRequest,
} from "../types/api";
import { TaskLinkPicker } from "./TaskLinkPicker";
```

Update the props interface:

```tsx
interface SlotEditorProps {
  block: PlannerTimeBlock;
  anchorRect: { top: number; left: number; width: number };
  tasks: PlannerTaskSummary[];
  otherLinkedIds?: Set<string>;
  onUpdate: (id: string, data: SlotUpdateRequest) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}
```

Update the function signature and add task-id state:

```tsx
export function SlotEditor({
  block,
  anchorRect,
  tasks,
  otherLinkedIds,
  onUpdate,
  onDelete,
  onClose,
}: SlotEditorProps) {
  const ref = useRef<HTMLDivElement>(null);
  const datePart = datePartFromDateTime(block.starts_at);
  const [title, setTitle] = useState(block.title);
  const [startTime, setStartTime] = useState(formatTime(block.starts_at));
  const [endTime, setEndTime] = useState(formatTime(block.ends_at));
  const [blockType, setBlockType] = useState(block.block_type);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>(
    () => block.tasks.map((task) => task.id),
  );
  const [error, setError] = useState<string | null>(null);

  const tasksById = useMemo(() => {
    const map = new Map<string, PlannerTaskSummary>();
    tasks.forEach((task) => map.set(task.id, task));
    block.tasks.forEach((task) => {
      if (!map.has(task.id)) map.set(task.id, task);
    });
    return map;
  }, [tasks, block.tasks]);

  const pickerTasks = useMemo(
    () => Array.from(tasksById.values()),
    [tasksById],
  );

  const derivedEffortCategory = useMemo(() => {
    for (const id of selectedTaskIds) {
      const t = tasksById.get(id);
      if (t?.effort_category) return t.effort_category;
    }
    return null;
  }, [selectedTaskIds, tasksById]);
```

Inside `handleSubmit`, replace the existing `onUpdate({ ... })` block with:

```tsx
    onUpdate(block.id, {
      title: normalizedTitle,
      starts_at: buildDateTime(datePart, startTime),
      ends_at: buildDateTime(datePart, endTime),
      block_type: blockType,
      task_ids: selectedTaskIds,
      effort_category:
        blockType === "task"
          ? (derivedEffortCategory as SlotUpdateRequest["effort_category"])
          : null,
    });
    onClose();
```

Add the `<TaskLinkPicker />` between the slot-type select and the error paragraph (after the `</label>` that closes the slot-type `<select>`):

```tsx
        <div className="mb-3">
          <TaskLinkPicker
            tasks={pickerTasks}
            selectedIds={selectedTaskIds}
            onChange={setSelectedTaskIds}
            otherLinkedIds={otherLinkedIds}
          />
        </div>
```

- [ ] **Step 4: Update `GridBlock` to forward the new props**

In `frontend/src/components/GridBlock.tsx`, update the `Props` interface:

```tsx
interface Props {
  block: PlannerTimeBlock | GCalEvent;
  type: "task" | "gcal";
  gridStartHour?: number;
  tasks?: PlannerTaskSummary[];
  otherLinkedIds?: Set<string>;
  onDelete?: (id: string) => void;
  onResize?: (id: string, newEndsAt: string) => void;
  onUpdate?: (id: string, data: SlotUpdateRequest) => void;
}
```

Add `PlannerTaskSummary` to the imports at the top:

```tsx
import type {
  GCalEvent,
  PlannerTaskSummary,
  PlannerTimeBlock,
  SlotUpdateRequest,
} from "../types/api";
```

Update the function signature to destructure `tasks` and `otherLinkedIds`:

```tsx
export function GridBlock({
  block,
  type,
  tasks: linkableTasks = [],
  otherLinkedIds,
  onDelete,
  onResize,
  onUpdate,
}: Props) {
```

In the `<SlotEditor ... />` call (around line 282), pass them through:

```tsx
          <SlotEditor
            block={block as PlannerTimeBlock}
            anchorRect={editorRect}
            tasks={linkableTasks}
            otherLinkedIds={otherLinkedIds}
            onUpdate={(id, data) => {
              if (onUpdate) {
                onUpdate(id, data);
              } else if (data.ends_at && onResize) {
                onResize(id, data.ends_at);
              }
            }}
            onDelete={handleDelete}
            onClose={() => setShowEditor(false)}
          />,
```

- [ ] **Step 5: Forward props from `TimeGrid` to `GridBlock`**

In `frontend/src/components/TimeGrid.tsx`, update each `<GridBlock ... />` call site to pass `tasks={openTasks}` and `otherLinkedIds={otherLinkedIds}`. There are typically two — one for scheduled blocks (around line 197) and one for gcal events. Only the scheduled-block call needs the new props (gcal blocks have no editor); add them anyway for consistency.

Example for the scheduled block render:

```tsx
        {scheduledBlocks.map((block) => (
          <GridBlock
            key={block.id}
            block={block}
            type="task"
            tasks={openTasks}
            otherLinkedIds={otherLinkedIds}
            onDelete={onDeleteBlock}
            onResize={onResizeBlock}
            onUpdate={onUpdateBlock}
          />
        ))}
```

Keep the existing prop list the same; only add the two new lines.

- [ ] **Step 6: Update existing `SlotEditor` tests to pass the new `tasks` prop**

In `frontend/src/__tests__/components/SlotEditor.test.tsx`, the three pre-existing tests instantiate `SlotEditor` without `tasks`. Add `tasks={[]}` to each render block:

```tsx
      <SlotEditor
        block={makeBlock()}
        anchorRect={{ top: 10, left: 10, width: 260 }}
        tasks={[]}
        onUpdate={onUpdate}
        onDelete={vi.fn()}
        onClose={vi.fn()}
      />
```

Also: the first existing test (`saves title, time, and block type changes`) asserts the exact update payload. Add `task_ids: []` to the expected object:

```tsx
    expect(onUpdate).toHaveBeenCalledWith("slot-1", {
      title: "Planner polish",
      starts_at: "2026-05-28T09:30:00",
      ends_at: "2026-05-28T10:30:00",
      block_type: "personal",
      task_ids: [],
      effort_category: null,
    });
```

- [ ] **Step 7: Run the SlotEditor tests**

Run: `cd frontend && npm test -- --run src/__tests__/components/SlotEditor.test.tsx`
Expected: PASS — 5 tests (3 existing updated, 2 new).

- [ ] **Step 8: Run the full frontend test suite to catch regressions**

Run: `cd frontend && npm test -- --run`
Expected: PASS for everything. The TimeGrid test needs the QueryClientProvider added in Task 6 — confirm it still passes.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/components/SlotEditor.tsx frontend/src/components/GridBlock.tsx frontend/src/components/TimeGrid.tsx frontend/src/__tests__/components/SlotEditor.test.tsx
git commit -m "feat(planner): add task linking to SlotEditor"
```

---

## Task 8: Lint, type-check, and end-to-end smoke test

**Files:** none modified.

- [ ] **Step 1: Run lint**

Run from repo root: `make lint`
Expected: exit 0. If `ruff` complains about unrelated files, leave them; only fix new failures from this branch.

- [ ] **Step 2: Run frontend type check**

Run: `cd frontend && npx tsc --noEmit`
Expected: exit 0.

- [ ] **Step 3: Manual smoke test**

Run from repo root: `make dev`. In a browser at http://localhost:5173/planner:

1. Drag on the grid to create a new slot. Verify the popover shows editable Start time and End time inputs prefilled to your drag range.
2. Change the End time to something different. Confirm the slot is created with the edited end time.
3. In the same popover, type a substring in the search input. Confirm only matching tasks appear in the dropdown.
4. Click a task in the dropdown — it should appear as a chip above the input.
5. Add a second task. Save. The slot should appear on the grid.
6. Click the saved slot to open `SlotEditor`. Confirm both linked tasks appear as chips. Remove one with `×`. Save. Verify by reopening that the chip stays removed.
7. Open a different slot's editor and link the same task you used in step 5 — the dropdown row should show "linked elsewhere" next to the task title. Confirm you can still link it (multi-link allowed).

- [ ] **Step 4: Commit if any lint/type fixes were needed**

```bash
git status
# If anything changed:
git add -A
git commit -m "chore(planner): lint/type fixes for slot editor changes"
```

If nothing changed, skip this step.

---

## Notes for the executor

- All file paths are absolute from the repo root unless otherwise noted.
- Run frontend commands from `frontend/` (or `cd frontend && ...` from root).
- Tests use Vitest + React Testing Library. `npm test -- --run <path>` runs a single file once.
- Don't add new dependencies; the picker is plain Tailwind, the hook uses TanStack Query (already in `useDayPlan`).
- If a test is flaky on first run, re-run once before debugging — `useQuery` mocks occasionally hit timing issues.
- Keep commits scoped to their task. Don't bundle Task 5's time inputs into the same commit as Task 6's picker wiring.
