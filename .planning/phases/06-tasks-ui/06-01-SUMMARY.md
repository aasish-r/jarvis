---
phase: 06-tasks-ui
plan: 01
subsystem: ui
tags: [react, react-query, react-router, tailwind, vitest, tdd]

# Dependency graph
requires:
  - phase: 02-frontend-baseline
    provides: TaskBoard, QuickAddModal, useBoardTasks, useWeekTasks, paper.design tokens
provides:
  - Pill primitive module (pillTokens + CyclePill + SelectPill + EstimatePill + GoalSelectPill barrel)
  - useGoals React Query hook keyed ['goals']
  - GoalFilterBar component with URL-param-backed filter state
  - Tasks.tsx wired to ?goal={id} (filters Week + Board views)
  - Priority-dominant sortFor() across every TaskBoard status column (overdue-first preserved in scheduled)
affects: [06-02-tasks-modal, 06-03-completion-animation]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Shared pill primitives under components/pills/ — reusable across modals and chrome bars"
    - "URL-param filter state via useSearchParams (mirrors existing ?view=board pattern)"
    - "Page-level filtering before passing data to children (TaskBoard signature unchanged)"

key-files:
  created:
    - frontend/src/components/pills/pillTokens.ts
    - frontend/src/components/pills/CyclePill.tsx
    - frontend/src/components/pills/SelectPill.tsx
    - frontend/src/components/pills/EstimatePill.tsx
    - frontend/src/components/pills/GoalSelectPill.tsx
    - frontend/src/components/pills/index.ts
    - frontend/src/hooks/useGoals.ts
    - frontend/src/components/GoalFilterBar.tsx
    - frontend/src/__tests__/GoalFilterBar.test.tsx
  modified:
    - frontend/src/components/QuickAddModal.tsx
    - frontend/src/components/TaskBoard.tsx
    - frontend/src/pages/Tasks.tsx
    - frontend/src/__tests__/TaskBoard.test.tsx

key-decisions:
  - "D-03 implemented: priority is sole primary sort across every column; recency tiebreaker per column"
  - "D-04 preserved: drag-between-status code path untouched; sortFor edits only"
  - "D-07 implemented: goal filter is the only chrome filter; no status toggle"
  - "D-08 implemented: GoalFilterBar rendered between view tabs and content area"
  - "Pill primitives extracted now (per PATTERNS.md recommendation) so Plans 02 and 03 import from one location"

patterns-established:
  - "Pill primitives module: barrel re-export at components/pills/ — every new pill consumer imports from './pills'"
  - "URL-param filter pattern: searchParams.get + setSearchParams with replace:true for shareable filter state"
  - "Page-level data filtering before component handoff (filteredBoard pattern)"

requirements-completed: [TASKS-01, TASKS-05, TASKS-07]

# Metrics
duration: 18min
completed: 2026-05-23
---

# Phase 06 Plan 01: Tasks UI Foundation Summary

**Extracted pill primitives into a shared module, added a goal filter bar with URL-param state, and switched every TaskBoard column to priority-dominant sort while preserving the overdue-first contract on the scheduled column.**

## Performance

- **Duration:** ~18 min
- **Started:** 2026-05-23T00:18:30Z
- **Completed:** 2026-05-23T00:25:00Z
- **Tasks:** 3 (Task 1.3 split into RED + GREEN per TDD)
- **Files modified:** 13 (9 new, 4 modified)

## Accomplishments
- Pill primitives (CyclePill / SelectPill / EstimatePill / pillTokens) live under `frontend/src/components/pills/` and are now imported from `QuickAddModal.tsx`. Plans 02 and 03 can compose them without touching `QuickAddModal.tsx`.
- `GoalSelectPill` (new): id-typed dropdown with `aria-label="Select goal"` and a leading `None` clear option — ready for both QuickAddModal pill row (Plan 02) and TaskDetailModal click-to-edit (Plan 02).
- `useGoals` hook clones `useGCalCalendars` line-for-line (queryKey `["goals"]`, staleTime 60_000).
- `GoalFilterBar` renders between view tabs and content with `aria-label="Filter tasks by goal"`; loading state disables the trigger and shows `Loading...`; the dropdown lists `All goals` plus only `status !== 'completed'` goals.
- `Tasks.tsx` filter wiring: `?goal={id}` is read into `goalFilter`; `tasksByDay` skips non-matching tasks for Week view; `filteredBoard` (memoized) pre-filters every board column before passing to `TaskBoard`. The `setBoard` setter still operates on the unfiltered board — optimistic moves continue to work, then the next render re-derives `filteredBoard`.
- `sortFor()` now sorts every column priority-first:
  - `pending_review` / `confirmed` (already priority-first — pinned by new test)
  - `in_progress` → `priority ASC` then `updated_at DESC`
  - `done` → `priority ASC` then `completed_at DESC`
  - `skipped` → `priority ASC` then `updated_at DESC`
  - `scheduled` (upcoming segment) → `priority ASC` then `scheduled_date` then `scheduled_time`; overdue-first contract intact via the same overdue/upcoming split.

## Task Commits

1. **Task 1.1: Extract pill primitives** — `64f6b2e` (refactor)
2. **Task 1.2: useGoals + GoalFilterBar + Tasks.tsx wiring** — `f9c7cee` (feat)
3. **Task 1.3 RED: Failing tests for priority-dominant sort** — `1231c4c` (test)
4. **Task 1.3 GREEN: Priority-dominant sortFor across columns** — `411189c` (feat)

## Files Created/Modified

### Created
- `frontend/src/components/pills/pillTokens.ts` — Shared pill class strings (pillBase, pillIdle, pillActive)
- `frontend/src/components/pills/CyclePill.tsx` — Generic cycle pill (lifted verbatim from QuickAddModal)
- `frontend/src/components/pills/SelectPill.tsx` — Generic select pill (lifted verbatim from QuickAddModal)
- `frontend/src/components/pills/EstimatePill.tsx` — Numeric estimate pill (lifted verbatim from QuickAddModal)
- `frontend/src/components/pills/GoalSelectPill.tsx` — New goal-aware pill with `None` clear option and `aria-label="Select goal"`
- `frontend/src/components/pills/index.ts` — Barrel re-export
- `frontend/src/hooks/useGoals.ts` — React Query hook for `listGoals()` (queryKey ['goals'], staleTime 60_000)
- `frontend/src/components/GoalFilterBar.tsx` — Filter chrome with `aria-label="Filter tasks by goal"`; default label `All goals`; lists only active goals
- `frontend/src/__tests__/GoalFilterBar.test.tsx` — Three vitest cases (default label, onChange selection, completed-goal exclusion)

### Modified
- `frontend/src/components/QuickAddModal.tsx` — Removed inline pill code (lines 16-153 deleted) and added `import { CyclePill, EstimatePill, SelectPill, pillBase } from './pills'`. No JSX or behavior change.
- `frontend/src/components/TaskBoard.tsx` — `sortFor()` now applies `priority ASC` as the primary key in every case; `scheduled` upcoming segment adds priority first, then date, then time. Overdue-first contract preserved.
- `frontend/src/pages/Tasks.tsx` — Reads `goalFilter` from URL; adds `setGoalFilter`; `tasksByDay` skips non-matching tasks; `filteredBoard` memo pre-filters columns; `<GoalFilterBar>` rendered between tabs row and content branch.
- `frontend/src/__tests__/TaskBoard.test.tsx` — Five new test cases pin the priority-dominant contract per column.

## Decisions Made

- **Pill primitives extracted as the very first task** (per PATTERNS.md `Shared Patterns / Pattern: Pill primitive constants` recommendation) so neither Plan 02 nor Plan 03 needs to touch `QuickAddModal.tsx`.
- **Page-level filtering chosen over a `goalFilter` prop on TaskBoard** (PATTERNS.md option a). Rationale: TaskBoard signature stays unchanged; filtering happens in one place; optimistic-move code path is untouched.
- **GoalSelectPill placeholder defaults to `"goal"`** so it can be used both in QuickAddModal (where the trigger reads `goal` in idle state) and elsewhere with a custom placeholder.
- **`GoalFilterBar` shows `"Loading..."` and disables the trigger while goals load** (per UI-SPEC Copywriting `Loading state (goals dropdown)` row). The active list defaults to `[]` so the dropdown stays renderable but only `All goals` is selectable until data arrives.

## Deviations from Plan

None — plan executed exactly as written. Acceptance criteria for every task verified via grep + tsc + lint + vitest. No package.json/lockfile changes (T-06-SC mitigation verified: `git diff frontend/package.json frontend/package-lock.json` returned empty).

## Issues Encountered

None substantive. Worktree had no `frontend/node_modules`; symlinked from the main repo (`ln -s /Users/arampalli/code/misc/jarvis/frontend/node_modules frontend/node_modules`) so `tsc`, `vitest`, and `eslint` could run. The symlink lives only inside the worktree filesystem (it is not staged or committed).

## TDD Gate Compliance

Task 1.3 followed the canonical TDD cycle:
- RED commit `1231c4c` added 5 tests; 4 of them failed against the pre-existing `sortFor()`. Confirmed failure output before proceeding.
- GREEN commit `411189c` added the `priority - priority` comparator to `in_progress`, `done`, `skipped`, and the upcoming branch of `scheduled`. All 9 tests in `TaskBoard.test.tsx` then passed.
- No REFACTOR commit — implementation is already minimal.

## Verification

- `npm test -- --run` — **48 test files, 234 tests, all passing**
- `npx tsc --noEmit` — clean (no errors)
- `npm run lint` (eslint src/) — clean (no errors)
- `git diff aae62f8 -- frontend/package.json frontend/package-lock.json` — empty (no new dependencies)
- Acceptance grep checks pass:
  - `grep -c "const pillBase" frontend/src/components/QuickAddModal.tsx` → 0
  - `grep -c "function CyclePill\|function SelectPill\|function EstimatePill" frontend/src/components/QuickAddModal.tsx` → 0
  - `grep -c 'aria-label="Select goal"' frontend/src/components/pills/GoalSelectPill.tsx` → 1
  - `grep -c "searchParams.get(\"goal\")" frontend/src/pages/Tasks.tsx` → 1
  - `grep -E "a\.priority\s*-\s*b\.priority" frontend/src/components/TaskBoard.tsx | wc -l` → 5

## Self-Check: PASSED

- All created files exist and have non-empty content.
- All four task commits exist in `git log --oneline aae62f8..HEAD`:
  - 64f6b2e refactor(06-01): extract pill primitives
  - f9c7cee feat(06-01): useGoals + GoalFilterBar
  - 1231c4c test(06-01): RED tests for priority sort
  - 411189c feat(06-01): GREEN priority-dominant sort
- DnD path in TaskBoard.tsx untouched (no diff lines on `moveLocally`, `onDragEnd`, or `updateTask`).

## Next Phase Readiness

Plan 02 (TaskDetailModal click-to-edit fields + QuickAddModal goal pill) can now:
- `import { CyclePill, EstimatePill, GoalSelectPill, SelectPill } from "../components/pills"` without touching `QuickAddModal.tsx`.
- Reuse the same outside-click and pill-active styling tokens.
- Read goals via `useGoals()` for any modal that needs the dropdown.

Plan 03 (completion animations) is independent of Plan 01's surface area and can proceed in parallel; nothing in this plan touched `BoardCard.tsx`, `TaskCard.tsx`, or `index.css` animation tokens.

## Deferred

- **TASKS-02 (list view with sortable columns)** — explicitly deferred per CONTEXT D-02. Recorded in PLAN frontmatter `deferred: [TASKS-02]`. No code added or removed for this requirement.

---
*Phase: 06-tasks-ui*
*Completed: 2026-05-23*
