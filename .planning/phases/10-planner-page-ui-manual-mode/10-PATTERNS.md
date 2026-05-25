# Phase 10: Planner Page UI (Manual Mode) - Pattern Map

**Mapped:** 2026-05-26
**Files analyzed:** 17 new/modified files
**Analogs found:** 15 / 17

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `frontend/src/pages/Planner.tsx` | page | request-response + event-driven | `frontend/src/pages/Tasks.tsx` | exact |
| `frontend/src/components/PlannerShell.tsx` | component (layout) | rendering | `frontend/src/components/AppShell.tsx` | role-match |
| `frontend/src/components/PlannerHeader.tsx` | component | rendering | `frontend/src/components/DateStrip.tsx` | exact |
| `frontend/src/components/TimeGrid.tsx` | component | event-driven | `frontend/src/components/JarvisTasksRail.tsx` | partial (droppable zones) |
| `frontend/src/components/TimeSlot.tsx` | component | event-driven | `frontend/src/components/JarvisTasksRail.tsx` (line 49-54) | partial (useDroppable) |
| `frontend/src/components/GridBlock.tsx` | component | event-driven | `frontend/src/components/DraggableTaskChip.tsx` | role-match |
| `frontend/src/components/ResizeHandle.tsx` | component | event-driven | none (novel interaction) | none |
| `frontend/src/components/TaskRail.tsx` | component | rendering + event-driven | `frontend/src/components/JarvisTasksRail.tsx` | exact |
| `frontend/src/components/UrgencySection.tsx` | component | rendering | `frontend/src/components/JarvisTasksRail.tsx` (section structure) | role-match |
| `frontend/src/components/TimeBudgetBar.tsx` | component | rendering | none (novel widget) | none |
| `frontend/src/components/ReasoningRail.tsx` | component | rendering | `frontend/src/components/CompanionRail.tsx` | role-match |
| `frontend/src/components/GuidelinesProgress.tsx` | component | rendering | `frontend/src/pages/Guidelines.tsx` | partial |
| `frontend/src/components/PlannerSetupCard.tsx` | component | rendering | `frontend/src/pages/Guidelines.tsx` (empty state, lines 211-236) | role-match |
| `frontend/src/hooks/useDayPlan.ts` | hook | request-response | `frontend/src/hooks/useWeekTasks.ts` | exact |
| `frontend/src/hooks/usePlannerSlots.ts` | hook | CRUD (mutations) | `frontend/src/hooks/useScheduleTask.ts` | exact |
| `frontend/src/api/planner.ts` | API module | CRUD | `frontend/src/api/tasks.ts` | exact |
| `frontend/src/types/api.ts` | type definitions | N/A | existing file (extend) | N/A |

**Modified files:**

| File | Change | Analog for Pattern |
|------|--------|-------------------|
| `frontend/src/App.tsx` | Add `/planner` route | existing route pattern (line 49-58) |
| `frontend/src/components/AppShell.tsx` | Add `/planner` to PATH_TO_PAGE, conditional layout | existing PATH_TO_PAGE map (lines 20-28) |
| `frontend/src/components/TopNav.tsx` | Add "Planner" to VERBS nav | existing VERBS structure (lines 13-38) |
| `frontend/src/types/api.ts` | Add `"planner"` to PageId, add DayPlan types | existing type union (lines 212-220) |

---

## Pattern Assignments

### `frontend/src/pages/Planner.tsx` (page, request-response + event-driven)

**Analog:** `frontend/src/pages/Tasks.tsx`

**Imports pattern** (lines 1-17):
```typescript
import { type DragEndEvent } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
// ... domain-specific component imports
import { useBoardTasks } from "../hooks/useBoardTasks";
import { useScheduleTask } from "../hooks/useScheduleTask";
import { useWeekTasks } from "../hooks/useWeekTasks";
import { formatLocalDate } from "../lib/dates";
import { tasksPageStore, useTasksPageStore } from "../stores/tasksPageStore";
import type { BoardTasks, Task } from "../types/api";
```

**DragEnd handler pattern** (lines 103-138):
```typescript
const handleDragEnd = useCallback(
  (event: DragEndEvent) => {
    const source = event.active.data.current as
      | Record<string, unknown>
      | undefined;
    const target = event.over?.data.current as
      | Record<string, unknown>
      | undefined;
    if (!source || !target) return;

    const zone = target.zone as string;
    const sourceType = source.type as string;
    const task = source.task as Task;

    if (zone === "day") {
      const date = target.date as string;
      if (sourceType === "backlog") {
        schedule({ task, date });
      }
      // ... more conditions
    } else if (zone === "backlog") {
      if (sourceType === "scheduled") {
        unschedule({ task });
      }
    }
  },
  [schedule, unschedule, reschedule, removeSuggestion],
);
```

**Store registration pattern** (lines 140-145):
```typescript
useEffect(() => {
  tasksPageStore.register({
    onDragEnd: handleDragEnd,
    openTaskDetail: setDetailTask,
  });
  return () => tasksPageStore.clear();
}, [handleDragEnd]);
```

**Page layout structure** (lines 148-150):
```typescript
return (
  <div className={isBoard ? "flex flex-col h-[calc(100vh-100px)]" : ""}>
    {/* ... content */}
  </div>
);
```

---

### `frontend/src/components/PlannerShell.tsx` (component, layout)

**Analog:** `frontend/src/components/AppShell.tsx` (lines 71-109)

**Three-column layout pattern** — adapt from AppShell's two-column:
```typescript
// AppShell current layout (to be conditionally replaced for /planner)
<div className="flex flex-col md:flex-row flex-1">
  <main className="flex-1 min-w-0 px-6 py-8 md:px-12 md:py-10">
    <Outlet />
  </main>
  <CompanionRail />
</div>
```

**PlannerShell should render:**
```
[Left Rail 240px] | [Center Grid flex-1 min-w-0] | [Right Rail 260px]
```

Using rail styling from `CompanionRail.tsx` (lines 61-63):
```typescript
<aside
  className={`shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative w-full`}
  style={{ maxWidth: `${railWidth}px` }}
>
```

---

### `frontend/src/components/PlannerHeader.tsx` (component, rendering)

**Analog:** `frontend/src/components/DateStrip.tsx`

**Day navigation pattern** (full file):
```typescript
interface Props {
  entryDates: Set<string>;
  selectedDate: string;
  onSelect: (date: string) => void;
}

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function getWeekDates(centerDate: string): string[] {
  const center = new Date(centerDate + "T12:00:00");
  const day = center.getDay();
  const monday = new Date(center);
  monday.setDate(center.getDate() - ((day + 6) % 7));
  const dates: string[] = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    dates.push(d.toISOString().slice(0, 10));
  }
  return dates;
}
```

**"Back to today" link pattern** (lines 141-148):
```typescript
{selectedDate !== today && (
  <button
    onClick={() => onSelect(today)}
    className="ml-auto text-[11px] text-accent-gold font-medium hover:underline"
  >
    &larr; Back to today
  </button>
)}
```

**Page title styling from `Guidelines.tsx`** (lines 113-114):
```typescript
<h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
  Guidelines
</h1>
```

---

### `frontend/src/components/TimeSlot.tsx` (component, event-driven)

**Analog:** `frontend/src/components/JarvisTasksRail.tsx` lines 49-54

**useDroppable registration pattern:**
```typescript
const { setNodeRef: setBacklogDropRef, isOver: isBacklogOver } = useDroppable({
  id: "rail-backlog",
  data: { zone: "backlog" },
});
```

**Drop indicator styling** (lines 300-304):
```typescript
{isBacklogOver && (
  <div className="border-2 border-dashed border-accent-gold rounded-md p-3 mb-3 text-center">
    <span className="text-[11px] text-accent-gold">
      Drop to unschedule
    </span>
  </div>
)}
```

For TimeSlot, adapt to:
```typescript
const { setNodeRef, isOver } = useDroppable({
  id: `slot-${time}`,
  data: { zone: "grid-slot", startsAt: time },
});
```

---

### `frontend/src/components/GridBlock.tsx` (component, event-driven)

**Analog:** `frontend/src/components/DraggableTaskChip.tsx`

**useDraggable pattern** (lines 26-30):
```typescript
const { attributes, listeners, setNodeRef, transform, isDragging } =
  useDraggable({
    id: dragId,
    data: dragData,
  });

const style = transform
  ? {
      transform: CSS.Translate.toString(transform),
      opacity: isDragging ? 0.5 : 1,
    }
  : undefined;
```

**Card styling conventions** (lines 48-54):
```typescript
className={`bg-bg-card border rounded cursor-grab active:cursor-grabbing transition-colors ${
  isSuggestion
    ? "border-accent-gold-pale border-l-2 border-l-accent-gold"
    : isOverdue
      ? "border-border-default border-l-2 border-l-accent-red"
      : "border-border-default"
} ${isDragging ? "opacity-50" : ""}`}
```

---

### `frontend/src/components/TaskRail.tsx` (component, rendering + event-driven)

**Analog:** `frontend/src/components/JarvisTasksRail.tsx`

**Rail structure** (lines 249-341 for idle state):
```typescript
return (
  <div className="flex flex-col h-full">
    <div className="px-6 py-5">
      <div className="text-[10px] uppercase tracking-wider text-accent-gold mb-1">
        Jarvis
      </div>
      <p className="text-[13px] text-text-muted">Planning your week</p>
    </div>

    <div className="flex-1 overflow-y-auto px-6" ref={setBacklogDropRef}>
      {/* Section header */}
      <div className="text-[9px] uppercase tracking-wider text-text-dim mb-2">
        Backlog &middot; {backlog.length} tasks
      </div>

      {/* Empty state */}
      {backlog.length === 0 && (
        <p className="text-[11px] text-text-dim italic">
          Backlog is empty &mdash; add tasks to get started.
        </p>
      )}

      {/* Task chips */}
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
      </div>
    </div>
  </div>
);
```

**Urgency tier grouping** (lines 56-76 for overdue logic):
```typescript
const overdueTasks = useMemo(() => {
  return backlog
    .filter(
      (t) =>
        t.status === "scheduled" &&
        t.scheduled_date &&
        t.scheduled_date < today,
    )
    .map((t) => ({
      task: t,
      overdueDays: Math.floor(
        (new Date().getTime() -
          new Date(t.scheduled_date + "T00:00:00").getTime()) /
          (1000 * 60 * 60 * 24),
      ),
    }));
}, [backlog, today]);
```

---

### `frontend/src/components/PlannerSetupCard.tsx` (component, rendering)

**Analog:** `frontend/src/pages/Guidelines.tsx` (lines 211-236)

**Empty state card pattern:**
```typescript
<div className="bg-bg-edit border-2 border-dashed border-border-default rounded-md p-8 text-center">
  <h2 className="font-serif text-[18px] font-normal text-text-primary mb-2">
    Set up your Guidelines
  </h2>
  <p className="text-sm text-text-muted mb-5">
    Tell Jarvis your time budgets and scheduling rules so it can plan
    your days within them.
  </p>
  <div className="flex justify-center gap-3">
    <button
      type="button"
      onClick={() => openCreateModal("time_budget")}
      className="text-xs text-accent-gold hover:underline"
    >
      + Add a budget
    </button>
  </div>
</div>
```

**Also reference:** `GCalReauthBanner.tsx` for the CTA button styling:
```typescript
<button
  type="button"
  onClick={handleReconnect}
  className="flex-shrink-0 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
>
  Reconnect
</button>
```

---

### `frontend/src/hooks/useDayPlan.ts` (hook, request-response)

**Analog:** `frontend/src/hooks/useWeekTasks.ts`

**Simple React Query hook pattern:**
```typescript
import { useQuery } from "@tanstack/react-query";
import { listWeekTasks } from "../api/tasks";

export function useWeekTasks(weekStart: string) {
  const {
    data: tasks = [],
    isLoading: loading,
    refetch,
  } = useQuery({
    queryKey: ["weekTasks", weekStart],
    queryFn: () => listWeekTasks(weekStart),
  });

  return { tasks, loading, refresh: refetch };
}
```

**Also reference `useGCalConnection.ts`** for staleTime/refetch options:
```typescript
export function useGCalConnection() {
  return useQuery({
    queryKey: ["gcal", "connection"],
    queryFn: getConnection,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
  });
}
```

---

### `frontend/src/hooks/usePlannerSlots.ts` (hook, CRUD mutations)

**Analog:** `frontend/src/hooks/useScheduleTask.ts`

**Optimistic mutation with rollback pattern** (lines 18-51):
```typescript
const schedule = useMutation({
  mutationFn: ({ task, date, time }: ScheduleVars) =>
    scheduleTask(task.id, date, time),

  onMutate: async ({ task, date }) => {
    await queryClient.cancelQueries({ queryKey: ["backlog"] });
    await queryClient.cancelQueries({ queryKey: ["weekTasks", weekStart] });

    const prevBacklog = queryClient.getQueryData<Task[]>(["backlog"]);
    const prevWeek = queryClient.getQueryData<Task[]>(["weekTasks", weekStart]);

    queryClient.setQueryData<Task[]>(["backlog"], (old = []) =>
      old.filter((t) => t.id !== task.id),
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
```

**Also reference `useGuidelines.ts`** for the cancel + optimistic + onSettled invalidation pattern (lines 34-55):
```typescript
const update = useMutation<Guideline, Error, { id: string; patch: GuidelinePatch }, { previous: Guideline[] | undefined }>({
  mutationFn: ({ id, patch }) => updateGuideline(id, patch),
  onMutate: async ({ id, patch }) => {
    await queryClient.cancelQueries({ queryKey: QUERY_KEY });
    const previous = queryClient.getQueryData<Guideline[]>(QUERY_KEY);
    queryClient.setQueryData<Guideline[]>(QUERY_KEY, (old) =>
      (old ?? []).map((g) => (g.id === id ? { ...g, ...patch } : g)),
    );
    return { previous };
  },
  onError: (_err, _vars, context) => {
    if (context?.previous) {
      queryClient.setQueryData(QUERY_KEY, context.previous);
    }
  },
  onSettled: invalidate,
});
```

---

### `frontend/src/api/planner.ts` (API module, CRUD)

**Analog:** `frontend/src/api/tasks.ts`

**API module structure** (lines 1-11, 37-39):
```typescript
import type { /* types */ } from "../types/api";
import api from "./client";

export async function listWeekTasks(date: string): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/week", { params: { date } });
  return res.data;
}

export async function scheduleTask(
  id: string,
  scheduledDate: string,
  scheduledTime?: string,
): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}/schedule`, {
    scheduled_date: scheduledDate,
    scheduled_time: scheduledTime,
  });
  return res.data;
}
```

For planner, endpoints will be:
- `GET /api/planner/day?date=YYYY-MM-DD` -> `DayPlan`
- `POST /api/planner/slots` -> create slot
- `PATCH /api/planner/slots/:id` -> update slot (move/resize)
- `DELETE /api/planner/slots/:id` -> cancel slot

---

### `frontend/src/components/ReasoningRail.tsx` (component, rendering)

**Analog:** `frontend/src/components/CompanionRail.tsx` (lines 60-113)

**Rail aside styling:**
```typescript
<aside
  className={`shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col relative w-full`}
  style={{ maxWidth: `${railWidth}px` }}
>
```

**Section content with pinned footer (guidelines progress):**
```typescript
<div className="flex flex-1 flex-col">
  <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
    {/* main content */}
  </div>
  <div className="px-6 py-4 border-t border-border-subtle">
    {/* pinned bottom content */}
  </div>
</div>
```

---

### Modified: `frontend/src/App.tsx` (add route)

**Pattern** (lines 49-58):
```typescript
<Route path="/" element={<Today />} />
<Route path="/journal" element={<Journal />} />
<Route path="/goals" element={<Goals />} />
<Route path="/guidelines" element={<Guidelines />} />
<Route path="/progress" element={<Progress />} />
<Route path="/weekly-summary" element={<WeeklySummary />} />
<Route path="/tasks" element={<Tasks />} />
<Route path="/fitness" element={<Fitness />} />
<Route path="/settings" element={<Settings />} />
```

Add: `<Route path="/planner" element={<Planner />} />` with lazy import at top.

---

### Modified: `frontend/src/components/AppShell.tsx` (PATH_TO_PAGE + conditional layout)

**PATH_TO_PAGE pattern** (lines 20-28):
```typescript
const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/goals": "goals",
  "/progress": "progress",
  "/weekly-summary": "weekly_summary",
  "/tasks": "tasks",
  "/settings": "settings",
};
```

Add: `"/planner": "planner"` entry.

**Conditional layout** — the planner page breaks out of the standard `<main> + <CompanionRail>` shell (UI-SPEC says "Breaks standard AppShell pattern"). The planner route should render `PlannerShell` instead of the default flex layout. Approach: check `location.pathname === "/planner"` and render alternate layout branch.

---

### Modified: `frontend/src/components/TopNav.tsx` (add Planner nav link)

**VERBS structure** (lines 13-38):
```typescript
const VERBS = [
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Weekly summary", path: "/weekly-summary" },
    ],
    matchPaths: ["/journal", "/weekly-summary"],
  },
  {
    label: "Track",
    defaultPath: "/goals",
    items: [
      { label: "Goals", path: "/goals" },
      { label: "Progress", path: "/progress" },
      { label: "Fitness", path: "/fitness" },
    ],
    matchPaths: ["/goals", "/progress", "/fitness"],
  },
  {
    label: "Plan",
    defaultPath: "/tasks",
    items: [{ label: "Tasks", path: "/tasks" }],
    matchPaths: ["/tasks"],
  },
];
```

Add `{ label: "Planner", path: "/planner" }` to the "Plan" verb's items and `"/planner"` to its matchPaths.

---

### Modified: `frontend/src/types/api.ts` (add PageId + DayPlan types)

**PageId union pattern** (lines 212-220):
```typescript
export type PageId =
  | "today"
  | "journal"
  | "goals"
  | "progress"
  | "weekly_summary"
  | "tasks"
  | "settings"
  | "fitness";
```

Add `| "planner"`.

---

## Shared Patterns

### DndContext Integration (AppShell-level)
**Source:** `frontend/src/components/AppShell.tsx` lines 51-68
**Apply to:** All planner drag interactions (TimeSlot droppables, GridBlock draggables, TaskRail chips)
```typescript
const [activeDragData, setActiveDragData] = useState<Record<string, unknown> | null>(null);

function handleDragStart(event: DragStartEvent) {
  setActiveDragData(event.active.data.current as Record<string, unknown>);
}

function handleDragEnd(event: DragEndEvent) {
  setActiveDragData(null);
  onDragEnd?.(event);
}

const sensors = useSensors(
  useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
);
```

### Page Store Pattern (cross-component communication)
**Source:** `frontend/src/stores/tasksPageStore.ts`
**Apply to:** Planner page needs its own store (or extends tasksPageStore) for `onDragEnd` registration
```typescript
import type { DragEndEvent } from "@dnd-kit/core";
import { useSyncExternalStore } from "react";

interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
}

let state: TasksPageState = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null };
const listeners = new Set<() => void>();

function emit() { listeners.forEach((l) => l()); }

export const tasksPageStore = {
  register(handlers: Partial<TasksPageState>) {
    state = { ...state, ...handlers };
    emit();
  },
  clear() { state = { onDragEnd: null, openTaskDetail: null, removeSuggestion: null }; emit(); },
  getSnapshot: () => state,
  subscribe: (listener: () => void) => { listeners.add(listener); return () => listeners.delete(listener); },
};

export function useTasksPageStore() {
  return useSyncExternalStore(tasksPageStore.subscribe, tasksPageStore.getSnapshot);
}
```

### Optimistic Mutation + Rollback
**Source:** `frontend/src/hooks/useScheduleTask.ts` lines 18-51
**Apply to:** `usePlannerSlots.ts` — all slot CRUD (create, move, resize, delete)
```typescript
// Pattern: cancel queries -> snapshot previous -> optimistic update -> return snapshot
// On error: restore snapshot
// On settled: invalidate to get server truth
onMutate: async (vars) => {
  await queryClient.cancelQueries({ queryKey: QUERY_KEY });
  const previous = queryClient.getQueryData(QUERY_KEY);
  queryClient.setQueryData(QUERY_KEY, (old) => /* optimistic transform */);
  return { previous };
},
onError: (_err, _vars, context) => {
  if (context?.previous) queryClient.setQueryData(QUERY_KEY, context.previous);
},
onSettled: () => queryClient.invalidateQueries({ queryKey: QUERY_KEY }),
```

### Tailwind v4 Token Usage
**Source:** `frontend/src/index.css` (full file)
**Apply to:** All new components
- Page background: `bg-bg-page` (#faf7f2)
- Rail background: `bg-bg-rail` (#f6f2ea)
- Card surface: `bg-bg-card` (#ffffff)
- Borders: `border-border-default`, `border-border-subtle`
- Text: `text-text-primary`, `text-text-muted`, `text-text-dim`
- Accent: `text-accent-gold`, `border-accent-gold`, `bg-accent-gold-pale`
- Destructive: `text-accent-red`, `border-accent-red`
- Page title: `font-serif text-[22px] font-normal tracking-tight`
- Uppercase labels: `text-[9px] uppercase tracking-wider text-text-dim`
- Body text: `text-[11px] text-text-primary`

### GCal Reauth Banner
**Source:** `frontend/src/components/GCalReauthBanner.tsx`
**Apply to:** PlannerSetupCard (step 2) and ReasoningRail fallback
```typescript
import { getConnectAuthUrl } from "../api/gcal";
import { useGCalConnection } from "../hooks/useGCalConnection";

// Conditional render based on connection status:
if (connection.data?.status !== "reauth_required") return null;

// CTA button:
<button
  type="button"
  onClick={handleReconnect}
  className="flex-shrink-0 px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
>
  Reconnect
</button>
```

### Error State Pattern
**Source:** `frontend/src/pages/Guidelines.tsx` lines 190-207
**Apply to:** Planner page when API fails
```typescript
{!loading && isError && (
  <div className="bg-bg-card border border-border-default rounded-md p-4">
    <h2 className="text-accent-red font-medium">
      Couldn't load Guidelines
    </h2>
    <p className="text-sm text-text-muted mt-1">
      Check your connection and try again. If this keeps happening, the
      server may be down.
    </p>
    <button
      type="button"
      onClick={() => refetch()}
      className="text-xs text-accent-gold hover:underline mt-2"
    >
      Retry
    </button>
  </div>
)}
```

### Settings Persistence (for setup dismissal)
**Source:** `frontend/src/hooks/useSettings.ts`
**Apply to:** PlannerSetupCard dismissal (`show_planner_setup: false`)
```typescript
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getSettings, updateSettings } from "../api/settings";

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

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `frontend/src/components/ResizeHandle.tsx` | component | event-driven | No vertical resize interaction exists in codebase; novel pointer-event-based drag for bottom-edge resize with 30-min snap |
| `frontend/src/components/TimeBudgetBar.tsx` | component | rendering | No progress bar component exists; build from scratch with `--color-accent-gold` fill, 4px height, rounded |

Both are small, self-contained components. ResizeHandle can reference the general `useDraggable` pattern but implements custom pointer-event logic for vertical resize. TimeBudgetBar is pure rendering (a div with width percentage).

---

## Metadata

**Analog search scope:** `frontend/src/` (pages, components, hooks, api, stores, types)
**Files scanned:** 15 analog candidates read in full
**Pattern extraction date:** 2026-05-26
