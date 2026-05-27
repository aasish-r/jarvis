# Phase 10 Plan 04: Drag Interactions

> **STATUS: ARCHIVED — completed 2026-05-26**
> Do NOT execute. Preserved as historical reference.

**Spec:** [../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md](../specs/2026-05-26-phase-10-planner-page-ui-manual-mode.md)

---

## Original Plan

---
phase: 10-planner-page-ui-manual-mode
plan: 04
type: execute
wave: 3
depends_on: [10-02, 10-03]
files_modified:
  - frontend/src/pages/Planner.tsx
  - frontend/src/components/ResizeHandle.tsx
  - frontend/src/components/GridBlock.tsx
  - frontend/src/components/TimeGrid.tsx
  - frontend/src/components/TaskRail.tsx
autonomous: true
requirements: [PLAN-03, PLAN-04, PLAN-05, PLAN-06]

must_haves:
  truths:
    - "Dragging a task chip from the left rail onto a grid slot creates a time_block via POST /api/planner/slots (D-08)"
    - "The new block appears at the dropped time position with duration = estimated_minutes or 30 min fallback (D-09)"
    - "The task disappears from the left rail immediately (optimistic update)"
    - "Dragging an existing task block to a new time slot updates starts_at/ends_at via PATCH"
    - "Dragging the resize handle on a block's bottom edge changes ends_at via PATCH (30-min snap) (D-02)"
    - "Deleting a block (right-click or delete icon) calls DELETE and animates the task back to the rail (D-06)"
    - "All mutations use optimistic updates with rollback on error"
  artifacts:
    - path: "frontend/src/components/ResizeHandle.tsx"
      provides: "Bottom-edge resize bar with pointer-event-based vertical drag, 30-min snap"
      min_lines: 40
    - path: "frontend/src/pages/Planner.tsx"
      provides: "handleDragEnd wiring: rail-to-grid (create), grid-to-grid (move)"
      contains: "handleDragEnd"
    - path: "frontend/src/components/GridBlock.tsx"
      provides: "ResizeHandle integration, delete action (context menu or icon), move animation"
  key_links:
    - from: "frontend/src/pages/Planner.tsx"
      to: "frontend/src/hooks/usePlannerSlots.ts"
      via: "calls createSlot on rail-to-grid drop, updateSlot on grid-to-grid move"
      pattern: "createSlot\\|updateSlot\\|deleteSlot"
    - from: "frontend/src/components/ResizeHandle.tsx"
      to: "frontend/src/hooks/usePlannerSlots.ts"
      via: "calls updateSlot with new ends_at on resize complete"
      pattern: "updateSlot"
    - from: "frontend/src/components/GridBlock.tsx"
      to: "frontend/src/hooks/usePlannerSlots.ts"
      via: "calls deleteSlot on delete action"
      pattern: "deleteSlot"
---

<objective>
Wire all drag interactions (drop-to-schedule, move, resize, delete) so the user can fully manipulate time blocks through direct manipulation on the grid.

Purpose: This is the core interaction loop — PLAN-03 (drag to schedule), PLAN-04 (resize), PLAN-05 (move), PLAN-06 (delete). Every action calls the backend slot CRUD via optimistic mutations, giving instant feedback while persisting server-side.

Output: Working drag-to-schedule from rail to grid, block move within grid, bottom-edge resize with 30-min snap, and block delete with fly-back animation.
</objective>

<execution_context>
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/workflows/execute-plan.md
@/Users/arampalli/code/misc/jarvis/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/PROJECT.md
@.planning/ROADMAP.md
@.planning/phases/10-planner-page-ui-manual-mode/10-CONTEXT.md
@.planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md
@.planning/phases/10-planner-page-ui-manual-mode/10-PATTERNS.md

<interfaces>
<!-- Plan 01 hooks -->
From frontend/src/hooks/usePlannerSlots.ts:
```typescript
export function usePlannerSlots(date: string): {
  createSlot: UseMutationResult<PlannerTimeBlock, Error, SlotCreateRequest>;
  updateSlot: UseMutationResult<PlannerTimeBlock, Error, { id: string; data: SlotUpdateRequest }>;
  deleteSlot: UseMutationResult<void, Error, string>;
}
```

From frontend/src/stores/plannerPageStore.ts:
```typescript
export const plannerPageStore = {
  register(handlers: { onDragEnd: (e: DragEndEvent) => void }): void;
  clear(): void;
};
```

<!-- DndKit event structure -->
From @dnd-kit/core:
```typescript
interface DragEndEvent {
  active: { id: string; data: { current: Record<string, unknown> } };
  over: { id: string; data: { current: Record<string, unknown> } } | null;
}
// active.data.current for task chips: { type: "backlog", task: PlannerTaskSummary }
// active.data.current for grid blocks: { zone: "grid-block", type: "scheduled", block: PlannerTimeBlock }
// over.data.current for grid slots: { zone: "grid-slot", startsAt: "09:00" }
```

UI-SPEC interaction contract:
- Drop target: highlighted row with dashed gold border + "Drop here - 11:30-12:00" label
- Default duration on drop: task.estimated_minutes or 30 min fallback
- Resize handle: centered 20px bar at block bottom, 2px height, gold on hover, ns-resize cursor
- Resize snap: 30-min increments, min 30 min
- Block delete: right-click context menu or delete icon on hover, 200ms fly-back to rail
- Block move: drag entire block, snap to 30-min slots
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: handleDragEnd wiring (rail-to-grid create + grid-to-grid move)</name>
  <files>frontend/src/pages/Planner.tsx, frontend/src/components/TimeGrid.tsx</files>
  <read_first>
    - frontend/src/pages/Planner.tsx (current state after Plans 02+03 — has useDayPlan, both rails, TimeGrid)
    - frontend/src/pages/Tasks.tsx (analog: handleDragEnd with zone-based routing, store registration pattern)
    - frontend/src/hooks/usePlannerSlots.ts (mutations to call: createSlot, updateSlot)
    - frontend/src/stores/plannerPageStore.ts (register pattern)
    - frontend/src/components/TimeGrid.tsx (current state — need to ensure grid-block draggable data propagates)
  </read_first>
  <action>
    Update `frontend/src/pages/Planner.tsx`:
    - Import `usePlannerSlots` and destructure `{ createSlot, updateSlot, deleteSlot }`
    - Implement `handleDragEnd` as `useCallback`:
      - Extract `source = event.active.data.current` and `target = event.over?.data.current`
      - If no source or no target, return early
      - CASE 1 — Rail-to-grid (create slot):
        - Condition: `source.type === "backlog"` AND `target.zone === "grid-slot"`
        - Extract task from `source.task` as PlannerTaskSummary
        - Extract `startsAt` from `target.startsAt` (string like "09:00")
        - Compute `starts_at` as ISO datetime: `selectedDate + "T" + startsAt + ":00"`
        - Compute duration: `task.estimated_minutes || 30` minutes
        - Compute `ends_at` by adding duration to starts_at
        - Call `createSlot.mutate({ block_type: "task", source: "manual", starts_at, ends_at, task_ids: [task.id], effort_category: task.effort_category })`
      - CASE 2 — Grid-to-grid (move block):
        - Condition: `source.zone === "grid-block"` AND `source.type === "scheduled"` AND `target.zone === "grid-slot"`
        - Extract block from `source.block` as PlannerTimeBlock
        - Extract new `startsAt` from `target.startsAt`
        - Compute block duration in minutes from existing `block.starts_at` and `block.ends_at`
        - Compute new `starts_at` and `ends_at` (preserving duration)
        - Call `updateSlot.mutate({ id: block.id, data: { starts_at: newStartsAt, ends_at: newEndsAt } })`
    - Register `handleDragEnd` via `plannerPageStore.register({ onDragEnd: handleDragEnd })` in useEffect (with cleanup `plannerPageStore.clear()`)
    - Pass `deleteSlot.mutate` as prop to TimeGrid (for block delete action)

    Update `frontend/src/components/TimeGrid.tsx` (if needed):
    - Ensure GridBlock components for scheduled task blocks have `useDraggable` data containing `{ zone: "grid-block", type: "scheduled", block }` — this should already exist from Plan 02 but verify the data shape matches what handleDragEnd expects
    - Pass `onDeleteBlock` callback to each task-type GridBlock
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/pages/Planner.tsx contains `handleDragEnd` useCallback with two cases: rail-to-grid and grid-to-grid
    - handleDragEnd checks `source.type === "backlog"` for create case
    - handleDragEnd checks `source.zone === "grid-block"` for move case
    - createSlot.mutate called with `block_type: "task"`, `source: "manual"`, computed `starts_at`/`ends_at`, `task_ids: [task.id]`
    - updateSlot.mutate called with block.id and new starts_at/ends_at preserving original duration
    - plannerPageStore.register called in useEffect with handleDragEnd
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>Dropping a task chip from the rail onto a grid slot creates a time block at that position. Dragging an existing block to a new slot moves it. Both use optimistic mutations for instant feedback.</done>
</task>

<task type="auto">
  <name>Task 2: ResizeHandle + block delete with fly-back animation</name>
  <files>frontend/src/components/ResizeHandle.tsx, frontend/src/components/GridBlock.tsx, frontend/src/components/TaskRail.tsx</files>
  <read_first>
    - frontend/src/components/GridBlock.tsx (current state from Plan 02 — add resize handle + delete action)
    - frontend/src/components/DraggableTaskChip.tsx (styling reference for interaction patterns)
    - frontend/src/hooks/usePlannerSlots.ts (updateSlot for resize, deleteSlot for delete)
    - .planning/phases/10-planner-page-ui-manual-mode/10-UI-SPEC.md (resize handle spec, block delete spec, animation contract)
  </read_first>
  <action>
    Create `frontend/src/components/ResizeHandle.tsx`:
    - Props: `blockId: string`, `currentEndsAt: string`, `startsAt: string`, `onResize: (id: string, newEndsAt: string) => void`, `rowHeight: number` (48)
    - Render: div at block bottom, `position: absolute; bottom: 0; left: 50%; transform: translateX(-50%)`, width 20px, height 2px
    - Resting style: bg-border-default (barely visible)
    - Parent hover style: bg-accent-gold (golden on block hover — use CSS group-hover or pass `isParentHovered` prop)
    - Cursor: `ns-resize`
    - Interaction: `onPointerDown` captures pointer, attaches `onPointerMove` + `onPointerUp` listeners to document
    - On pointer move: calculate delta Y from initial position, snap to nearest 30-min increment (`Math.round(deltaY / rowHeight) * rowHeight`), show visual feedback by temporarily adjusting parent height (via a state callback or CSS variable)
    - On pointer up: compute new `ends_at` = original ends_at + (snapped delta in minutes). Enforce minimum 30 min (one row). Call `onResize(blockId, newEndsAt)`. Clean up listeners.
    - Use `touch-action: none` and `user-select: none` during drag
    - Respect `prefers-reduced-motion`: skip visual height animation, just snap on release

    Update `frontend/src/components/GridBlock.tsx`:
    - For task-type blocks only: render `<ResizeHandle>` at bottom of block
    - Pass `onResize` callback that calls `updateSlot.mutate({ id, data: { ends_at: newEndsAt } })`
    - Accept `onResize` and `onDelete` as props
    - Add delete interaction: on right-click (`onContextMenu`), show a minimal context menu (single "Remove from schedule" item) OR show a delete icon (X) on hover in the top-right corner. Per UI-SPEC trigger is "Right-click context menu or delete icon on hover" — implement the hover delete icon (simpler, more discoverable):
      - Absolute positioned X icon in top-right corner, visible only on hover
      - `text-text-dim hover:text-accent-red` transition
      - On click: call `onDelete(block.id)`
    - Fly-back animation on delete: add a CSS class `animate-flyback` that transitions `opacity: 0; transform: translateX(-100px) scale(0.8)` over 200ms ease-out. Apply it before calling onDelete (use a brief state flag + setTimeout to delay the API call by 200ms so animation plays first).
    - Track `isHovered` state for showing resize handle color + delete icon

    Update `frontend/src/components/TaskRail.tsx` (minor):
    - Add `aria-live="polite"` on the task count element so screen readers announce when a task returns to the rail after deletion (per accessibility contract)
  </action>
  <verify>
    <automated>cd /Users/arampalli/code/misc/jarvis/frontend && npx tsc --noEmit && echo "PASS"</automated>
  </verify>
  <acceptance_criteria>
    - frontend/src/components/ResizeHandle.tsx uses onPointerDown/Move/Up for vertical drag
    - frontend/src/components/ResizeHandle.tsx snaps to 30-min increments (deltaY / 48 rounded)
    - frontend/src/components/ResizeHandle.tsx enforces minimum 30-min duration
    - frontend/src/components/ResizeHandle.tsx calls onResize with new ends_at ISO string on pointer up
    - frontend/src/components/GridBlock.tsx renders ResizeHandle only for task-type blocks
    - frontend/src/components/GridBlock.tsx shows delete icon on hover (top-right X, text-text-dim hover:text-accent-red)
    - frontend/src/components/GridBlock.tsx applies fly-back animation class before delete
    - frontend/src/components/TaskRail.tsx has `aria-live="polite"` on task count for accessibility
    - `npx tsc --noEmit` passes
  </acceptance_criteria>
  <done>Blocks can be resized by dragging the bottom edge (30-min snap, min 30 min). Blocks can be deleted via hover X icon with 200ms fly-back animation. The task reappears in the left rail. All interactions backed by optimistic mutations with rollback.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| User interaction -> API mutations | Drag/resize/delete trigger POST/PATCH/DELETE with user-controlled time values |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-10-08 | Tampering | Slot create/update with arbitrary times | mitigate | Backend validates starts_at < ends_at, enforces user_id ownership on PATCH/DELETE; frontend computes times from 30-min grid positions (not freeform input) |
| T-10-09 | Denial of Service | Rapid resize pointer events | accept | Resize only fires API call on pointerUp (not during move); debounce not needed since each resize is a single PATCH |
| T-10-10 | Repudiation | Block creation/deletion without audit | mitigate | Backend logs all slot mutations; source field tracks "manual" origin |
</threat_model>

<verification>
- `npx tsc --noEmit` passes
- Drag task from left rail to grid slot -> block appears at correct time, task disappears from rail
- Drag block to new time -> block moves, API called with new times
- Drag resize handle down -> block grows by 30-min increments, stops at minimum 30 min
- Click delete icon on block -> fly-back animation plays, block removed, task returns to rail
- If API fails: optimistic update rolls back (block returns to original position)
</verification>

<success_criteria>
All four PLAN requirements (03, 04, 05, 06) are implemented: drag-to-schedule, resize, move, and delete. Each action provides instant visual feedback via optimistic mutations and persists server-side. The fly-back animation on delete provides spatial continuity.
</success_criteria>

<output>
Create `.planning/phases/10-planner-page-ui-manual-mode/10-04-SUMMARY.md` when done
</output>

---

## Execution Summary

---
phase: 10-planner-page-ui-manual-mode
plan: 04
subsystem: ui
tags: [react, dnd-kit, drag-and-drop, pointer-events, css-animation, optimistic-update]

# Dependency graph
requires:
  - phase: 10-planner-page-ui-manual-mode (plans 01-03)
    provides: TimeGrid, GridBlock, TaskRail, usePlannerSlots, plannerPageStore, DraggableTaskChip
provides:
  - handleDragEnd wiring (rail-to-grid create, grid-to-grid move)
  - ResizeHandle component with 30-min snap
  - Block delete with fly-back animation
  - Full drag interaction loop for manual scheduling
affects: [10-05-empty-states, 10-06-final-polish, 11-ai-day-planner]

# Tech tracking
tech-stack:
  added: []
  patterns: [pointer-event-based resize, optimistic-mutation-backed drag interactions, fly-back CSS animation]

key-files:
  created: [frontend/src/components/ResizeHandle.tsx]
  modified: [frontend/src/pages/Planner.tsx, frontend/src/components/GridBlock.tsx, frontend/src/components/TimeGrid.tsx, frontend/src/components/TaskRail.tsx]

key-decisions:
  - "Pointer events (not mouse events) for resize — works on touch devices, simpler capture model"
  - "Fly-back animation via CSS @keyframes with 200ms delay before API call — allows visual feedback before deletion"
  - "Hover delete icon (X) over right-click context menu — more discoverable, simpler implementation"

patterns-established:
  - "Resize pattern: pointer capture on handle, snap to rowHeight increments, min enforcement, single PATCH on release"
  - "Delete pattern: visual animation first (200ms), then API call via setTimeout"

requirements-completed: [PLAN-03, PLAN-04, PLAN-05, PLAN-06]

# Metrics
duration: 4min
completed: 2026-05-25
---

# Phase 10 Plan 04: Drag Interactions Summary

**Full drag-to-schedule, move, resize (30-min snap), and delete (fly-back animation) wired to optimistic slot mutations**

## Performance

- **Duration:** 4 min
- **Started:** 2026-05-25T20:19:29Z
- **Completed:** 2026-05-25T20:23:32Z
- **Tasks:** 2
- **Files modified:** 5

## Accomplishments
- handleDragEnd with two cases: rail-to-grid (creates slot with task duration) and grid-to-grid (moves block preserving duration)
- ResizeHandle component using pointer events for vertical drag with 30-min snap and minimum 30-min enforcement
- Block delete via hover X icon with 200ms fly-back CSS animation before API call
- All mutations backed by usePlannerSlots optimistic updates with automatic rollback on error

## Task Commits

Each task was committed atomically:

1. **Task 1: handleDragEnd wiring (rail-to-grid create + grid-to-grid move)** - `f0a3ace` (feat)
2. **Task 2: ResizeHandle + block delete with fly-back animation** - `0fc6e54` (feat)

## Files Created/Modified
- `frontend/src/components/ResizeHandle.tsx` - Pointer-event-based bottom-edge resize with 30-min snap
- `frontend/src/pages/Planner.tsx` - handleDragEnd useCallback with two-case routing + slot mutations
- `frontend/src/components/GridBlock.tsx` - ResizeHandle integration, hover delete icon, fly-back animation
- `frontend/src/components/TimeGrid.tsx` - onResizeBlock prop pass-through to GridBlock
- `frontend/src/components/TaskRail.tsx` - aria-live polite region for screen reader task count announcements

## Decisions Made
- Used pointer events (not mouse events) for resize — works cross-platform including touch
- Chose hover delete icon (X) over right-click context menu — more discoverable for users
- Animation plays before deletion (200ms setTimeout) — gives visual confirmation before API call
- Respects prefers-reduced-motion: skips fly-back and hover transform animations

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
- node_modules not present in worktree — ran `npm install` before type-checking (expected for fresh worktree)

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness
- All four PLAN requirements (03, 04, 05, 06) implemented: drag-to-schedule, resize, move, delete
- Ready for Plan 05 (empty states) and Plan 06 (final polish)
- The interaction loop is complete — blocks can be created, moved, resized, and deleted through direct manipulation

---
*Phase: 10-planner-page-ui-manual-mode*
*Completed: 2026-05-25*
