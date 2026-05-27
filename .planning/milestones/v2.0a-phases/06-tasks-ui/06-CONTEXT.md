# Phase 6: Tasks UI (Board + List) - Context

**Gathered:** 2026-05-21
**Status:** Ready for planning

<domain>
## Phase Boundary

Enhance the existing Tasks page with a third view (list view dropped — see D-02), improved board UX (priority-dominant sort), inline task creation enhancements, click-to-edit fields in the detail modal, completion animations, and goal filtering. All surfaces conform to paper.design tokens.

**In scope:**
- Existing Board view: make priority the dominant sort within each status column
- Existing Week view: completion animation (slide to bottom of day section)
- Board view: completion animation (animate to Done column)
- TaskDetailModal: add click-to-edit for title, priority, due date, scheduled date/time, estimated_minutes, goal-link
- QuickAddModal: add goal-link and due-date fields
- Goal filter: dropdown to scope tasks to a specific goal (applies to both views)
- Inline task creation: InlineTaskInput stays title-only for speed
- paper.design token conformance audit on all modified surfaces

**Out of scope (explicitly):**
- List view (TASKS-02 deferred — user doesn't want it; not needed for downstream phases)
- Priority-lane board (P1-P5 columns) — priority is a sort signal, not a visual grouping
- Status filter toggle ("show completed") — completion animation + move-to-bottom handles this naturally
- Bulk actions (multi-select, bulk complete/skip)
- Search / find task by title
- Task templates or recurring tasks

</domain>

<decisions>
## Implementation Decisions

### View structure
- **D-01:** **Three tabs stay as two: Week + Board.** No list view, no priority-lane board. Priority is a sort signal within existing views, not a separate grouping. The "Board" tab remains the status-kanban but with priority as the dominant sort within each column.
- **D-02:** **TASKS-02 (list view) is deferred.** Not needed for backend planning or any downstream phase. Week + Board covers the user's needs.

### Board view behavior
- **D-03:** **Priority-dominant sort within columns.** In each status column, tasks sort by priority (P1 first) then by created_at descending. Overdue items in the "scheduled" column still float to top per existing logic.
- **D-04:** **Drag between board columns changes status** (existing behavior preserved). No priority-lane drag.

### Completion UX
- **D-05:** **Week view:** completed task animates to bottom of its day section with fade (opacity transition + position slide). Stays visible with strikethrough.
- **D-06:** **Board view:** completed task animates from its current column to the Done column immediately.

### Filtering
- **D-07:** **Goal filter only.** A goal dropdown filter applies to both views. No status toggle needed — completion animation handles visibility naturally.
- **D-08:** Filter placement: above content, below view tabs. Horizontal bar with goal dropdown.

### Inline editing (TaskDetailModal)
- **D-09:** **Click-to-edit fields.** Each metadata field (priority, due date, estimate, goal, scheduled date/time) shows its value as text. Click it -> turns into an input/dropdown. Click away or Enter to save. One field at a time.
- **D-10:** **Title is also click-to-edit** in the modal header (click the h2 to rename).
- **D-11:** **Goal-link field** uses a dropdown of user's active goals (fetched from goals API).

### Task creation
- **D-12:** **QuickAddModal is the primary creation path.** Enhance it with goal-link dropdown and due-date picker. InlineTaskInput stays title-only for speed.
- **D-13:** QuickAddModal already has priority + effort_level + effort_category. Add: goal-link dropdown, due-date picker.

### Claude's Discretion
- Animation library choice (CSS transitions vs. framer-motion vs. dnd-kit built-in animations)
- Exact animation timing/easing for completion slide
- Whether goal dropdown in filter bar shows "All goals" as default or shows when a goal is selected
- Detail modal field layout refinements (grid arrangement of click-to-edit fields)
- Whether to migrate `useBoardTasks` hook from manual fetch to React Query (alignment with rest of codebase)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 6: Tasks UI (Board + List)" — goal, success criteria
- `.planning/REQUIREMENTS.md` §"Tasks UI" — TASKS-01 through TASKS-08 (note: TASKS-02 deferred per D-02)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — "All UI phases (6, 7, 8, 10, 11) MUST consult paper.design via Paper MCP before coding"

### Prior phase context
- `.planning/phases/05-timezone-foundation/05-CONTEXT.md` — D-08/D-09 define which date call sites are tz-aware (tasks service already refactored)

### Existing code (what to enhance)
- `frontend/src/pages/Tasks.tsx` — orchestrator page (view switching, DnD context, week/board routing)
- `frontend/src/components/TaskBoard.tsx` — status-kanban board (6 columns, sort logic, DnD between columns)
- `frontend/src/components/TaskCard.tsx` — rich task card (week view, draggable, priority badges)
- `frontend/src/components/BoardCard.tsx` — board column card (simpler, no drag, click to detail)
- `frontend/src/components/TaskDetailModal.tsx` — detail/edit modal (currently read-only metadata grid)
- `frontend/src/components/QuickAddModal.tsx` — task creation (title + priority + effort, needs goal + due date)
- `frontend/src/components/TasksViewTabs.tsx` — view tab switcher
- `frontend/src/components/InlineTaskInput.tsx` — inline title-only creation in day sections
- `frontend/src/stores/tasksPageStore.ts` — cross-component coordination (useSyncExternalStore)
- `frontend/src/hooks/useBoardTasks.ts` — board data fetching (manual, not React Query)
- `frontend/src/hooks/useWeekTasks.ts` — week data fetching
- `backend/app/domains/tasks/service.py` — board/list/backlog/schedule service functions
- `backend/app/domains/tasks/schemas.py` — TaskResponse, BoardResponse, ScheduleRequest
- `backend/app/domains/goals/service.py` — goals API for the goal dropdown

### Conventions
- `CLAUDE.md` (root) — paper.design is source of truth for UI; Tailwind 4 tokens
- `frontend/CLAUDE.md` — React 19, TypeScript strict, Tailwind for all styling

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`TaskBoard.tsx` + `BoardColumn.tsx` + `BoardCard.tsx`:** Status-kanban already renders 6 columns with sort logic. Priority-dominant sort is a one-line change to `sortFor()` function.
- **`@dnd-kit/core`:** Already wired up for drag between columns (status change) and drag-to-day (schedule). Animation hooks available via `@dnd-kit/utilities`.
- **`TaskDetailModal.tsx`:** Has the metadata grid layout (lines 308-340). Each cell just needs click-to-edit wrapping.
- **`QuickAddModal.tsx`:** Has `CyclePill` and `SelectPill` reusable picker components. Goal dropdown can use `SelectPill` pattern.
- **`InlineEdit.tsx`:** Already exists — likely a click-to-edit component that can be reused in the modal.
- **`tasksPageStore`:** Cross-component coordination via `useSyncExternalStore`. Use for animation coordination (completion state).

### Established Patterns
- **View switching via URL param:** `?view=board` (set via `useSearchParams`). If a third view were added, it would follow this pattern.
- **React Query for data:** `useWeekTasks` uses React Query. `useBoardTasks` uses manual `useState`/`useEffect` — consider aligning.
- **DnD pattern:** `DndContext` wraps content, `useDraggable`/`useDroppable` on elements, `onDragEnd` in parent page.
- **API client pattern:** functions in `frontend/src/api/tasks.ts` call axios, hooks call API functions.
- **Paper.design tokens:** Classes like `bg-bg-card`, `border-border-default`, `text-text-primary`, `accent-gold`, `accent-red` already in use throughout.

### Integration Points
- **Goal dropdown data:** `frontend/src/api/goals.ts` — needs a `listGoals()` call. Backend `goals/service.py` has `list_goals(db, user_id)`.
- **Board sort change:** `TaskBoard.tsx:sortFor()` function (line ~38) — add priority as primary sort key within each column.
- **Completion animation → state update:** Complete a task → optimistic UI update (fade/move) → server confirm → query invalidation.

</code_context>

<specifics>
## Specific Ideas

- **"Can't we just show higher priority items at the top in all columns?"** — user's exact framing. Priority is organizational metadata that floats important work up, not a kanban dimension.
- **"Inline edits are already there. Add the missing ones like goal edit etc in the modal experience."** — modal is THE edit surface; no new slide-out panels or on-card editors.
- Completion in week view: animate to bottom (not disappear). Completion in board view: animate to Done column.
- Goal filter is wanted; status toggle is not (completion animation handles it).

</specifics>

<deferred>
## Deferred Ideas

- **TASKS-02 (list view with sortable columns)** — user explicitly doesn't want it. Not needed for any downstream phase. Revisit if task count grows significantly.
- **Priority-lane board (P1-P5 as columns)** — user prefers priority as sort signal within status columns. Could be a future "planning mode" view.
- **Status filter toggle ("Show completed")** — not needed given completion animation moves done tasks to bottom/Done column.
- **Search/find task** — useful when task count is high; defer to a future phase.
- **Bulk actions** — multi-select + bulk complete/skip. Defer.

</deferred>

---

*Phase: 6-Tasks UI (Board + List)*
*Context gathered: 2026-05-21*
