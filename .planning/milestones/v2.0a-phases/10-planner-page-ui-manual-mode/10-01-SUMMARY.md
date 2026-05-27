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
