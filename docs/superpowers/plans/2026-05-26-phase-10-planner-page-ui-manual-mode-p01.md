# Phase 10 Plan 01: Planner Data Layer + Route Wiring

> **STATUS: ARCHIVED — completed 2026-05-26**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)

---

## Original Plan

---
phase: 10-planner-page-ui-manual-mode
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - frontend/src/types/api.ts
  - frontend/src/api/planner.ts
  - frontend/src/hooks/useDayPlan.ts
  - frontend/src/hooks/usePlannerSlots.ts
  - frontend/src/stores/plannerPageStore.ts
  - frontend/src/App.tsx
  - frontend/src/components/TopNav.tsx
  - frontend/src/components/AppShell.tsx
  - backend/app/domains/planner/schemas.py
autonomous: true
requirements: [PLAN-01, PLAN-03, PLAN-07, PLAN-10]

must_haves:
  truths:
    - "DayPlan TypeScript types mirror the backend Pydantic schema exactly (including due_date on PlannerTaskSummary)"
    - "useDayPlan hook fetches from GET /api/planner/day and returns typed DayPlan"
    - "usePlannerSlots hook provides create/update/delete mutations with optimistic updates"
    - "plannerPageStore registers onDragEnd handler and is consumed by AppShell"
    - "/planner route exists in App.tsx and TopNav renders Planner link under Plan verb"
    - "AppShell renders PlannerShell (three-column) instead of default layout on /planner (D-03, D-14)"
    - "Backend TaskSummaryOut includes due_date field for urgency tier classification"
  artifacts:
    - path: "frontend/src/types/api.ts"
      provides: "DayPlan, TimeBlockOut, TaskSummaryOut (with due_date), GuidelineProgressOut types + 'planner' in PageId"
      contains: "DayPlan"
    - path: "frontend/src/api/planner.ts"
      provides: "fetchDayPlan, createSlot, updateSlot, deleteSlot"
      exports: ["fetchDayPlan", "createSlot", "updateSlot", "deleteSlot"]
    - path: "frontend/src/hooks/useDayPlan.ts"
      provides: "React Query hook for GET /api/planner/day"
      exports: ["useDayPlan"]
    - path: "frontend/src/hooks/usePlannerSlots.ts"
      provides: "Mutation hooks for slot CRUD with optimistic rollback"
      exports: ["usePlannerSlots"]
    - path: "frontend/src/stores/plannerPageStore.ts"
      provides: "plannerPageStore for cross-component DragEnd dispatch"
      exports: ["plannerPageStore", "usePlannerPageStore"]
    - path: "frontend/src/App.tsx"
      provides: "/planner route pointing to Planner page"
    - path: "frontend/src/components/AppShell.tsx"
      provides: "Conditional three-column layout on /planner, PATH_TO_PAGE entry"
    - path: "backend/app/domains/planner/schemas.py"
      provides: "TaskSummaryOut with due_date: date | None"
      contains: "due_date"
  key_links:
    - from: "frontend/src/hooks/useDayPlan.ts"
      to: "/api/planner/day"
      via: "fetchDayPlan in api/planner.ts"
      pattern: "queryKey.*dayPlan"
    - from: "frontend/src/hooks/usePlannerSlots.ts"
      to: "/api/planner/slots"
      via: "createSlot/updateSlot/deleteSlot in api/planner.ts"
      pattern: "useMutation"
    - from: "frontend/src/components/AppShell.tsx"
      to: "frontend/src/stores/plannerPageStore.ts"
      via: "usePlannerPageStore import"
      pattern: "usePlannerPageStore"
---

<objective>
Establish the data layer, route wiring, AppShell integration, and backend due_date contract for the Planner page so that subsequent plans can build UI components directly against typed hooks and a registered page store.

Purpose: Downstream plans (TimeGrid, TaskRail, drag interactions) need typed DayPlan data, slot mutations, and a registered page store to handle cross-component drag events. The backend due_date field is needed by Plan 10-03 for urgency tier classification. Wiring these first prevents every subsequent plan from touching the same shared files.

Output: Backend TaskSummaryOut with due_date, TypeScript types matching backend DayPlan schema, API module, React Query hooks, page store, route entry, and conditional three-column AppShell layout for /planner.
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/PROJECT.md
@.planning/ROADMAP.md
@.planning/STATE.md
@.planning/phases/10-planner-page-ui-manual-mode/10-CONTEXT.md
@.planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md
@.planning/phases/10-planner-page-ui-manual-mode/10-PATTERNS.md

<interfaces>
<!-- Backend schema contract (source of truth for frontend types) -->

From backend/app/domains/planner/schemas.py:
```python
class TaskSummaryOut(BaseModel):
    id: str
    title: str
    priority: int
    effort_category: str | None
    goal_id: str | None
    estimated_minutes: int | None
    completed_at: datetime | None

class TimeBlockOut(BaseModel):
    id: str
    starts_at: datetime
    ends_at: datetime
    block_type: Literal["task", "focus", "break", "personal"]
    source: Literal["manual", "ai", "telegram"]
    status: Literal["planned", "cancelled"]
    effort_category: str | None
    notes: str | None
    tasks: list[TaskSummaryOut]

class TimeBudgetProgress(BaseModel):
    category: str
    target_minutes: int
    period: Literal["daily", "weekly"]
    current_minutes: float
    week_start: date | None
    days_elapsed: int | None
    days_remaining: int | None

class RuleProgress(BaseModel):
    type: Literal["no_meetings_before", "no_meetings_after", "protect_block"]
    start_time: str | None
    end_time: str | None

class RuleViolation(BaseModel):
    gcal_event_id: str | None
    time_block_id: str | None
    summary: str
    reason: str

class GuidelineProgressOut(BaseModel):
    guideline_id: str
    kind: Literal["time_budget", "rule"]
    is_hard: bool
    dow_applies_today: bool
    time_budget: TimeBudgetProgress | None
    rule: RuleProgress | None
    rule_violations: list[RuleViolation]

class DayPlan(BaseModel):
    date: date
    scheduled_blocks: list[TimeBlockOut]
    gcal_events: list[dict]
    unscheduled_tasks: list[TaskSummaryOut]
    guidelines: list[GuidelineProgressOut]

class SlotCreateRequest(BaseModel):
    block_type: Literal["task", "focus", "break", "personal"]
    source: Literal["manual", "ai", "telegram"] = "manual"
    starts_at: datetime
    ends_at: datetime
    effort_category: Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None = None
    notes: str | None = None
    task_ids: list[str] = []

class SlotUpdateRequest(BaseModel):
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    block_type: Literal["task", "focus", "break", "personal"] | None = None
    effort_category: Literal["deep_work", "errand", "admin", "creative", "social", "exercise"] | None = None
    notes: str | None = None
    task_ids: list[str] | None = None
```

From frontend/src/stores/tasksPageStore.ts (pattern to mirror):
```typescript
interface TasksPageState {
  onDragEnd: ((e: DragEndEvent) => void) | null;
  openTaskDetail: ((task: Task) => void) | null;
  removeSuggestion: ((taskId: string) => void) | null;
  flashCompleting: ((taskId: string) => void) | null;
}
```

From frontend/src/components/AppShell.tsx (current layout):
```typescript
const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today", "/journal": "journal", "/goals": "goals",
  "/progress": "progress", "/weekly-summary": "weekly_summary",
  "/tasks": "tasks", "/settings": "settings",
};
// Current layout: <main flex-1> + <CompanionRail>
// Planner needs: conditional branch rendering PlannerShell instead
```
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Backend due_date + DayPlan types + API module + useDayPlan hook</name>
  <files>backend/app/domains/planner/schemas.py, frontend/src/types/api.ts, frontend/src/api/planner.ts, frontend/src/hooks/useDayPlan.ts</files>
  <read_first>
    - backend/app/domains/planner/schemas.py (add due_date to TaskSummaryOut)
    - backend/app/domains/planner/compute_day.py (verify unscheduled_tasks query includes due_date from Task model)
    - backend/app/domains/tasks/models.py (confirm Task model has due_date field)
    - frontend/src/types/api.ts (current types -- add DayPlan types and extend PageId union)
    - frontend/src/api/tasks.ts (analog for API module structure: import pattern, api.get/patch/delete usage)
    - frontend/src/hooks/useWeekTasks.ts (analog for simple React Query read hook)
  </read_first>
  <action>
    1. In `backend/app/domains/planner/schemas.py`:
       - Add `due_date: date | None` field to `TaskSummaryOut` (between `goal_id` and `estimated_minutes`)
       - Import `date` from `datetime` if not already imported

    2. In `backend/app/domains/planner/compute_day.py`:
       - Verify that the unscheduled_tasks query loads Task objects with `due_date` attribute. Since TaskSummaryOut uses `from_attributes=True` and the Task model has `due_date`, it should auto-populate. Confirm this by tracing the ORM query.

    3. In `frontend/src/types/api.ts`:
       - Add `| "planner"` to the `PageId` union (after "fitness")
       - Add interfaces: `PlannerTaskSummary` (id, title, priority, effort_category, goal_id, due_date: string | null, estimated_minutes, completed_at), `PlannerTimeBlock` (id, starts_at, ends_at, block_type, source, status, effort_category, notes, tasks: PlannerTaskSummary[]), `TimeBudgetProgress` (category, target_minutes, period, current_minutes, week_start, days_elapsed, days_remaining), `RuleProgress` (type, start_time, end_time), `RuleViolation` (gcal_event_id, time_block_id, summary, reason), `GuidelineProgress` (guideline_id, kind, is_hard, dow_applies_today, time_budget, rule, rule_violations), `GCalEvent` (as Record<string, unknown> -- backend passes dicts through), `DayPlan` (date, scheduled_blocks, gcal_events, unscheduled_tasks, guidelines)
       - Add request interfaces: `SlotCreateRequest` (block_type, source, starts_at, ends_at, effort_category, notes, task_ids), `SlotUpdateRequest` (all optional: starts_at, ends_at, block_type, effort_category, notes, task_ids)

    4. Create `frontend/src/api/planner.ts`:
       - Import types from `../types/api` and `api` from `./client`
       - `fetchDayPlan(date: string): Promise<DayPlan>` -- GET `/planner/day` with `params: { date }`
       - `createSlot(data: SlotCreateRequest): Promise<PlannerTimeBlock>` -- POST `/planner/slots`
       - `updateSlot(id: string, data: SlotUpdateRequest): Promise<PlannerTimeBlock>` -- PATCH `/planner/slots/${id}`
       - `deleteSlot(id: string): Promise<void>` -- DELETE `/planner/slots/${id}`

    5. Create `frontend/src/hooks/useDayPlan.ts`:
       - Mirror `useWeekTasks` pattern: `useQuery` with queryKey `["dayPlan", date]`, queryFn calls `fetchDayPlan(date)`
       - Add `staleTime: 30_000` and `refetchOnWindowFocus: true`
       - Return `{ dayPlan, loading, error, refetch }`
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/backend && python -c "from app.domains.planner.schemas import TaskSummaryOut; assert 'due_date' in TaskSummaryOut.model_fields" && cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit 2>&1 | head -20</automated>
  </verify>
  <acceptance_criteria>
    - backend/app/domains/planner/schemas.py TaskSummaryOut contains `due_date: date | None`
    - frontend/src/types/api.ts contains `| "planner"` in PageId union
    - frontend/src/types/api.ts contains `export interface DayPlan`
    - frontend/src/types/api.ts contains `export interface PlannerTaskSummary` with `due_date: string | null`
    - frontend/src/types/api.ts contains `export interface PlannerTimeBlock`
    - frontend/src/types/api.ts contains `export interface GuidelineProgress`
    - frontend/src/api/planner.ts exports `fetchDayPlan`, `createSlot`, `updateSlot`, `deleteSlot`
    - frontend/src/hooks/useDayPlan.ts exports `useDayPlan` with queryKey `["dayPlan", date]`
    - `npx tsc --noEmit` passes with zero errors
  </acceptance_criteria>
  <done>Backend TaskSummaryOut includes due_date for urgency tier classification. All DayPlan types match backend schema (including due_date), API module covers all 4 endpoints, useDayPlan hook provides typed data -- zero TypeScript errors.</done>
</task>

<task type="auto">
  <name>Task 2: usePlannerSlots mutations + page store + route wiring + AppShell layout</name>
  <files>frontend/src/hooks/usePlannerSlots.ts, frontend/src/stores/plannerPageStore.ts, frontend/src/App.tsx, frontend/src/components/TopNav.tsx, frontend/src/components/AppShell.tsx, frontend/src/pages/Planner.tsx</files>
  <read_first>
    - frontend/src/hooks/useScheduleTask.ts (analog for optimistic mutation with rollback)
    - frontend/src/stores/tasksPageStore.ts (analog for page store pattern)
    - frontend/src/App.tsx (existing route structure -- add /planner route)
    - frontend/src/components/TopNav.tsx (VERBS array -- add to "Plan" verb items)
    - frontend/src/components/AppShell.tsx (PATH_TO_PAGE map + layout branch logic)
    - frontend/src/pages/Tasks.tsx (analog for page-level component with store registration)
  </read_first>
  <action>
    1. Create `frontend/src/hooks/usePlannerSlots.ts`:
       - Mirror `useScheduleTask` optimistic pattern
       - Export `usePlannerSlots(date: string)` returning `{ createSlot, updateSlot, deleteSlot }` mutations
       - Each mutation: `onMutate` cancels `["dayPlan", date]` queries, snapshots previous DayPlan, applies optimistic transform to `queryClient.setQueryData`; `onError` restores snapshot; `onSettled` invalidates `["dayPlan", date]`
       - `createSlot` optimistic: append new block to `scheduled_blocks`, remove matching task from `unscheduled_tasks` (match by task_ids[0])
       - `updateSlot` optimistic: update `starts_at`/`ends_at` on matching block
       - `deleteSlot` optimistic: remove block from `scheduled_blocks`, add its tasks back to `unscheduled_tasks`

    2. Create `frontend/src/stores/plannerPageStore.ts`:
       - Mirror `tasksPageStore` pattern exactly: `useSyncExternalStore` + emit/subscribe
       - Interface `PlannerPageState`: `onDragEnd: ((e: DragEndEvent) => void) | null`
       - Export `plannerPageStore` with `register`, `clear`, `getSnapshot`, `subscribe`
       - Export `usePlannerPageStore()` hook

    3. Create `frontend/src/pages/Planner.tsx`:
       - Minimal placeholder page that renders a div with `className="flex h-[calc(100vh-56px)]"` and three child divs:
         - Left rail: `className="w-[240px] shrink-0 border-r border-border-subtle bg-bg-rail"` with text "Task Rail"
         - Center: `className="flex-1 min-w-0 bg-bg-page"` with text "Time Grid"
         - Right rail: `className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail"` with text "Reasoning Rail"
       - Import and call `plannerPageStore.register({ onDragEnd: handleDragEnd })` in a useEffect (with `plannerPageStore.clear()` cleanup) -- handleDragEnd is a stub useCallback for now
       - Named export: `export function Planner()`

    4. In `frontend/src/App.tsx`:
       - Add import: `import { Planner } from "./pages/Planner"`
       - Add route: `<Route path="/planner" element={<Planner />} />` after the /tasks route

    5. In `frontend/src/components/TopNav.tsx`:
       - Add `{ label: "Planner", path: "/planner" }` to the "Plan" verb's `items` array
       - Add `"/planner"` to the "Plan" verb's `matchPaths` array

    6. In `frontend/src/components/AppShell.tsx`:
       - Add `"/planner": "planner"` to `PATH_TO_PAGE`
       - Import `usePlannerPageStore` from `../stores/plannerPageStore`
       - In `handleDragEnd`, also call `plannerOnDragEnd?.(event)` where `plannerOnDragEnd` comes from `usePlannerPageStore()`
       - Conditional layout: when `location.pathname === "/planner"`, render `<Outlet />` directly (without the wrapping `<main>` + `<CompanionRail>`) so the Planner page controls its own three-column layout. Keep the DndContext + DragOverlay wrapping regardless of route.
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "TSC OK"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/hooks/usePlannerSlots.ts exports `usePlannerSlots` with three mutation objects
    - frontend/src/stores/plannerPageStore.ts exports `plannerPageStore` and `usePlannerPageStore`
    - frontend/src/App.tsx contains `path="/planner"` route with `element={<Planner />}`
    - frontend/src/components/TopNav.tsx contains `{ label: "Planner", path: "/planner" }` in the Plan verb items
    - frontend/src/components/AppShell.tsx contains `"/planner": "planner"` in PATH_TO_PAGE
    - frontend/src/components/AppShell.tsx conditionally renders Outlet without CompanionRail wrapper when pathname is "/planner"
    - frontend/src/pages/Planner.tsx exports `Planner` component with three-column flex layout
    - frontend/src/pages/Planner.tsx calls `plannerPageStore.register` in useEffect with cleanup
    - `npx tsc --noEmit` passes with zero errors
  </acceptance_criteria>
  <done>Slot mutations provide optimistic CRUD. Page store registered for DragEnd dispatch. Navigating to /planner shows a three-column placeholder layout. Planner link appears under "Plan" in TopNav. AppShell renders custom layout (no CompanionRail) for /planner route.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| client -> API | Frontend calls GET /api/planner/day, POST/PATCH/DELETE /api/planner/slots with JWT |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-10-01 | Spoofing | planner API calls | mitigate | All API calls go through api/client.ts which attaches JWT from auth context; unauthorized calls return 401 |
| T-10-02 | Tampering | optimistic cache | accept | Optimistic updates are local-only; onSettled always refetches server truth; stale data is transient (max ~1s) |
| T-10-03 | Information Disclosure | DayPlan response | mitigate | Backend scopes all queries by user_id from JWT; frontend never stores other users' data |
</threat_model>

<verification>
- `npx tsc --noEmit` passes (type safety across all new files)
- `npm run dev` starts without errors and /planner renders the three-column skeleton
- TopNav shows "Planner" link under the "Plan" dropdown
- AppShell does NOT render CompanionRail when on /planner
- Backend TaskSummaryOut includes due_date field
</verification>

<success_criteria>
All data-layer plumbing (types with due_date, API, hooks, store), backend schema extension, and routing (App.tsx, TopNav, AppShell conditional layout) are wired. Subsequent plans can import `useDayPlan`, `usePlannerSlots`, and `plannerPageStore` directly without touching these shared files. Plan 10-03 can use `due_date` for urgency tier classification immediately.
</success_criteria>

<output>
Create `.planning/phases/10-planner-page-ui-manual-mode/10-01-SUMMARY.md` when done
</output>

---

## Execution Summary

---
phase: 10-planner-page-ui-manual-mode
plan: 01
subsystem: frontend/planner-data-layer, backend/planner-schema
tags: [types, hooks, routing, optimistic-mutations, page-store]
dependency_graph:
  requires: [09-01, 09-02]
  provides: [useDayPlan, usePlannerSlots, plannerPageStore, DayPlan-types, /planner-route]
  affects: [frontend/src/types/api.ts, frontend/src/components/AppShell.tsx, frontend/src/components/TopNav.tsx]
tech_stack:
  added: []
  patterns: [optimistic-mutations-with-rollback, useSyncExternalStore-page-store, conditional-appshell-layout]
key_files:
  created:
    - frontend/src/api/planner.ts
    - frontend/src/hooks/useDayPlan.ts
    - frontend/src/hooks/usePlannerSlots.ts
    - frontend/src/stores/plannerPageStore.ts
    - frontend/src/pages/Planner.tsx
  modified:
    - backend/app/domains/planner/schemas.py
    - frontend/src/types/api.ts
    - frontend/src/App.tsx
    - frontend/src/components/TopNav.tsx
    - frontend/src/components/AppShell.tsx
decisions:
  - "Planner page renders directly in DndContext without CompanionRail wrapping"
  - "Page store only exposes onDragEnd (minimal interface for Plan 01)"
  - "usePlannerSlots returns named mutations (createSlot/updateSlot/deleteSlot) not mutate functions"
metrics:
  duration: 4m
  completed: 2026-05-25
  tasks_completed: 2
  tasks_total: 2
  files_created: 5
  files_modified: 5
---

# Phase 10 Plan 01: Planner Data Layer + Route Wiring Summary

Backend due_date on TaskSummaryOut, full DayPlan TypeScript types, API module with 4 endpoints, useDayPlan React Query hook, usePlannerSlots optimistic mutations, plannerPageStore for drag dispatch, /planner route + TopNav link, and conditional three-column AppShell layout.

## What Was Built

### Backend (Task 1)
- Added `due_date: date | None` to `TaskSummaryOut` in `schemas.py` -- enables urgency tier classification in Plan 10-03. The existing `compute_day._load_unscheduled_tasks` query already loads Task objects with `due_date` via ORM; `from_attributes=True` auto-populates the field.

### Frontend Types (Task 1)
- Extended `PageId` union with `"planner"`
- Added 9 new interfaces to `types/api.ts`: `PlannerTaskSummary`, `PlannerTimeBlock`, `TimeBudgetProgress`, `RuleProgress`, `RuleViolation`, `GuidelineProgress`, `GCalEvent`, `DayPlan`, `SlotCreateRequest`, `SlotUpdateRequest`
- All types mirror the backend Pydantic schema exactly (including `due_date` on `PlannerTaskSummary`)

### API Module (Task 1)
- `frontend/src/api/planner.ts` with `fetchDayPlan`, `createSlot`, `updateSlot`, `deleteSlot`
- Uses the standard `api` client (JWT attached via interceptor)

### useDayPlan Hook (Task 1)
- React Query hook with `queryKey: ["dayPlan", date]`
- `staleTime: 30_000`, `refetchOnWindowFocus: true`
- Returns `{ dayPlan, loading, error, refetch }`

### usePlannerSlots Hook (Task 2)
- Three mutations with full optimistic updates and rollback:
  - `createSlot`: appends optimistic block, removes assigned tasks from unscheduled
  - `updateSlot`: patches starts_at/ends_at/block_type/effort_category/notes on matching block
  - `deleteSlot`: removes block, restores its tasks to unscheduled
- All mutations invalidate `["dayPlan", date]` on settle

### Page Store (Task 2)
- `plannerPageStore` mirrors `tasksPageStore` pattern (useSyncExternalStore)
- Exposes `register`, `clear`, `getSnapshot`, `subscribe`
- Interface: `{ onDragEnd: ((e: DragEndEvent) => void) | null }`

### Route Wiring (Task 2)
- `/planner` route in `App.tsx` renders `<Planner />` component
- TopNav "Plan" verb: added `{ label: "Planner", path: "/planner" }` and `"/planner"` to matchPaths
- AppShell: `"/planner": "planner"` in PATH_TO_PAGE

### AppShell Conditional Layout (Task 2)
- When `location.pathname === "/planner"`, renders `<Outlet />` directly (no `<main>` wrapper, no `<CompanionRail>`)
- DndContext + DragOverlay remain active regardless of route
- `plannerOnDragEnd` called in handleDragEnd alongside task store handler

### Planner Page Placeholder (Task 2)
- Three-column flex layout: Task Rail (240px) | Time Grid (flex-1) | Reasoning Rail (260px)
- Registers `plannerPageStore.register({ onDragEnd })` in useEffect with cleanup

## Deviations from Plan

None - plan executed exactly as written.

## Verification Results

- `npx tsc --noEmit` passes with zero errors
- `eslint` passes on all new/modified files
- `ruff check` + `ruff format --check` pass on backend schema
- Backend `TaskSummaryOut.model_fields` confirms `due_date` present
- No file deletions, no untracked files left

## Self-Check: PASSED
