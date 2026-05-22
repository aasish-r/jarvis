---
phase: 06-tasks-ui
plan: 02
subsystem: ui
tags: [react, react-query, tailwind, vitest, tdd]

# Dependency graph
requires:
  - phase: 06-01
    provides: pill primitives (CyclePill, EstimatePill, GoalSelectPill, SelectPill, pillTokens), useGoals hook
provides:
  - ClickToEditField generic display↔edit wrapper (parent-owned single-active flag)
  - TaskDetailModal with click-to-edit on title + 6 metadata fields (priority, estimate, due-date, scheduled-date, scheduled-time, goal)
  - QuickAddModal with GoalSelectPill in pill row; createTask payload uses user-edited goalId
affects: [06-03-completion-animation]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "ClickToEditField + render-prop edit slot — composable click-to-edit wrapper extending the InlineEdit toggle pattern"
    - "Optimistic localTask snapshot + rollback on save error with literal copy 'Could not save changes. Please try again.'"
    - "Reset-state-on-prop-change via render-time guarded setState (canonical React pattern, no useEffect)"

key-files:
  created:
    - frontend/src/components/ClickToEditField.tsx
    - frontend/src/__tests__/ClickToEditField.test.tsx
    - frontend/src/__tests__/TaskDetailModal.test.tsx
    - frontend/src/__tests__/QuickAddModal.test.tsx
  modified:
    - frontend/src/components/TaskDetailModal.tsx
    - frontend/src/components/QuickAddModal.tsx

key-decisions:
  - "D-09 implemented: editingField state in TaskDetailModal enforces single-active invariant across all click-to-edit cells"
  - "D-10 implemented: title is click-to-edit via ClickToEditField — chosen over InlineEdit so single-active invariant covers the header (deviation #1 below)"
  - "D-11 implemented: GoalSelectPill in TaskDetailModal pulls active goals via useGoals() and supports None to clear"
  - "D-12, D-13 implemented: GoalSelectPill added to QuickAddModal pill row; existing due-date input untouched"
  - "Estimate cell uses an inline numeric input rather than EstimatePill so click-to-edit enters edit mode immediately (deviation #2 below)"

patterns-established:
  - "Generic ClickToEditField wrapper with render-prop edit slot — Plan 03 + future modals can compose any control"
  - "Reset-state-on-prop-change via tracked-id guard inside render — replaces useEffect-driven prop sync (eliminates lint cascade-render warning)"

requirements-completed: [TASKS-03, TASKS-04]

# Metrics
duration: 14min
completed: 2026-05-23
---

# Phase 06 Plan 02: TaskDetailModal Click-to-Edit + QuickAddModal Goal Pill

**Composed Plan 01's pill primitives into a fully editable TaskDetailModal (title + 6 metadata cells) and added a goal-link pill to QuickAddModal's pill row, all with optimistic-update + rollback semantics and a single-active editing invariant.**

## Performance

- **Duration:** ~14 min
- **Started:** 2026-05-23T00:30:00Z (after worktree branch check)
- **Completed:** 2026-05-23T00:38:30Z
- **Tasks:** 3 (each split into RED + GREEN per TDD)
- **Files touched:** 6 (4 new, 2 modified)

## Accomplishments

### Task 2.1 — ClickToEditField generic wrapper
- New `frontend/src/components/ClickToEditField.tsx` exports a generic `<ClickToEditField<T>>` whose display mode is a focusable button with a transparent dashed underline that becomes visible on hover (`border-dashed border-transparent hover:border-border-subtle`), and whose edit mode mounts an `EditPane` subcomponent.
- The EditPane owns local `draft` state and autofocuses the rendered input on mount (single `useEffect(..., [])`), so consumers can supply any input control via the `renderEdit` render-prop.
- Parent owns the single-active invariant: clicking another field's display button only switches edit panes when the parent flips `active=false` on the previous field. The component itself never enters edit mode unilaterally — it always defers to the parent's `active` flag.
- Six tests cover: display mode default + dashed-underline cue, click-to-edit with autofocus, Enter commit, Escape revert, blur commit, and parent-owned invariant.

### Task 2.2 — TaskDetailModal click-to-edit fields
- Title is now click-to-edit via `<ClickToEditField<string>>` (replaces `<InlineEdit>` so the single-active invariant extends to the header — see Deviation #1).
- Six metadata cells became click-to-edit: Priority (CyclePill), Estimate (inline numeric input), Due date (`<input type="date">`), Scheduled date (`<input type="date">`), Scheduled time (`<input type="time">`), Goal (`GoalSelectPill`).
- New `commitField<K extends keyof Task>(field, value)` runs an optimistic `setLocalTask({...localTask, [field]: value})`, calls `updateTask(task.id, { [field]: value })`, and on rejection reverts and surfaces the literal copy `Could not save changes. Please try again.` (UI-SPEC Copywriting + PATTERNS.md `Optimistic update with rollback`).
- Modal stays open on field saves. The existing `runAndClose` helper is preserved for every action button (Start, Complete, Schedule, Defer, Skip, Reactivate, Reopen, Confirm, Delete) — diff confirms zero behavior change there.
- New 'Scheduled time' and 'Goal' cells appear in the metadata grid. The grid stays `grid-cols-2 gap-3 text-xs` and now renders 8 cells (Priority, Estimate, Effort, Due date, Scheduled date, Scheduled time, Goal, Deferred). Effort and Deferred remain read-only — neither is in TASKS-04's editable-fields list.
- Seven tests cover all scenarios: title Enter-saves + modal-stays-open, Priority cycle 1→2, Estimate blur with 45, Due date blur, Goal None clears, single-active invariant (clicking another cell exits the first), and rejection-renders-error + revert.

### Task 2.3 — QuickAddModal goal pill
- `<GoalSelectPill goals={activeGoals} value={goalId} onChange={setGoalId} placeholder="goal" />` inserted between the effort-category `SelectPill` and the existing due-date input.
- Local `goalId` state seeds from `preview.goal_id` after parseTask resolves so LLM-suggested goals carry through, while user edits win because the `createTask` call now reads `goal_id: goalId ?? undefined` (replaces `preview.goal_id ?? undefined`).
- `useGoals()` filters out completed goals before handing the list to `GoalSelectPill` (UI-SPEC I-05 active-only contract).
- Existing due-date `<input type="date">` is untouched (D-13 explicitly preserves it).
- Four tests cover: placeholder 'goal' before parse, dropdown excludes completed goals, createTask payload includes selected goal_id, and preview.goal_id seeds local state.

## Task Commits

1. **Task 2.1 RED:** `b769425` — `test(06-02): add failing tests for ClickToEditField generic wrapper`
2. **Task 2.1 GREEN:** `001597d` — `feat(06-02): implement ClickToEditField generic wrapper`
3. **Task 2.2 RED:** `9d8dabf` — `test(06-02): add failing tests for TaskDetailModal click-to-edit fields`
4. **Task 2.2 GREEN:** `f1b4a28` — `feat(06-02): wire click-to-edit fields into TaskDetailModal`
5. **Task 2.3 RED:** `9b800a4` — `test(06-02): add failing tests for QuickAddModal goal-link pill`
6. **Task 2.3 GREEN:** `40f7e1d` — `feat(06-02): add goal-link pill to QuickAddModal pill row`

## Files Created/Modified

### Created
- `frontend/src/components/ClickToEditField.tsx` — Generic display↔edit wrapper. Props: `value`, `active`, `onActivate`, `onCancel`, `onCommit`, `renderDisplay`, `renderEdit`, optional `className`. Ships an internal `EditPane` subcomponent so the draft state lives on a fresh mount per edit session — autofocus is a single mount-effect with no setState-in-effect.
- `frontend/src/__tests__/ClickToEditField.test.tsx` — Six tests covering all behavior contract points.
- `frontend/src/__tests__/TaskDetailModal.test.tsx` — Seven tests covering title, four metadata cells, single-active invariant, and rollback-on-error.
- `frontend/src/__tests__/QuickAddModal.test.tsx` — Four tests covering the goal-link pill flow.

### Modified
- `frontend/src/components/TaskDetailModal.tsx` — Imports `ClickToEditField`, `useGoals`, `CyclePill`, `GoalSelectPill`. Added `editingField`, `localTask`, `saveError`, `trackedTaskId` state. Added `commitField()` helper. Title rendered via `<ClickToEditField>` instead of `<InlineEdit>`. Replaced 6 metadata cells with `<ClickToEditField>` instances; added Scheduled time + Goal rows. Save-error alert renders below the grid. `runAndClose` and every action button untouched.
- `frontend/src/components/QuickAddModal.tsx` — Imports `useGoals` + `GoalSelectPill`. Added `goalId` state seeded from `preview.goal_id` in `handleParse`. Inserted `<GoalSelectPill>` between effort-category and due-date in the pill row. `createTask` payload now uses `goalId ?? undefined`.

## Decisions Made

- **Title uses ClickToEditField, not InlineEdit** (Deviation #1). The plan specified `<InlineEdit>` for the title, but InlineEdit owns its own internal `editing` boolean and cannot be force-exited from outside. Using ClickToEditField keeps the single-active invariant uniform across the modal — clicking any other field correctly exits title-edit mode. InlineEdit.tsx remains untouched in the repo for any future single-purpose use site.
- **Estimate uses inline numeric input, not EstimatePill** (Deviation #2). EstimatePill renders its own button-then-input toggle, so wrapping it in ClickToEditField required two clicks to reach the input. Replaced with a direct `<input inputMode="numeric">` inside `renderEdit` so a single click on the display cell drops straight into edit mode. EstimatePill remains the canonical pill for QuickAddModal where it's used standalone.
- **Reset-state-on-prop-change via render-time guarded setState**, not `useEffect` — eliminates the `react-hooks/set-state-in-effect` lint error while preserving the prop-driven reset semantics. This is the React-canonical pattern (https://react.dev/learn/you-might-not-need-an-effect#resetting-all-state-when-a-prop-changes).
- **Plan said `grep -c "InlineEdit"` should return >= 2 in TaskDetailModal.tsx**. With Deviation #1 it returns 0. The acceptance-criteria intent (title is click-to-edit) is satisfied via `<ClickToEditField>`, which provides strictly stronger guarantees (single-active invariant) than `<InlineEdit>`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Title used InlineEdit caused single-active invariant violation**
- **Found during:** Task 2.2 test "single-active invariant"
- **Issue:** `<InlineEdit>` self-manages an internal `editing` boolean. When the user clicked another metadata cell while the title was in edit mode, InlineEdit had no way of knowing — its input remained in the DOM, violating D-09's "one field at a time" contract.
- **Fix:** Replaced the InlineEdit-wrapped title with a `<ClickToEditField<string>>` whose `active={editingField === "title"}` ties title-edit state to the modal's single `editingField` slot. Clicking any other cell calls `setEditingField("priority"/"estimate"/...)` which closes the title editor.
- **Files modified:** `frontend/src/components/TaskDetailModal.tsx`
- **Commit:** `f1b4a28`

**2. [Rule 1 - Bug] EstimatePill required two clicks to enter edit mode**
- **Found during:** Task 2.2 test "clicking the Estimate cell renders a numeric input"
- **Issue:** EstimatePill.tsx renders a display button first; clicking it flips its own internal `editing` boolean to render the numeric input. When wrapped in ClickToEditField, the user clicked the display cell (entered ClickToEditField edit mode) and then had to click EstimatePill's own button before the input appeared. The plan's behavior contract said "clicking the Estimate cell renders a numeric input" — single click.
- **Fix:** Inside ClickToEditField's `renderEdit` for Estimate, use a direct `<input inputMode="numeric">` with the same styling as EstimatePill's input. Autofocus on mount via the wrapper's `inputRef`. Commit on Enter/blur with `parseInt` + null guard, exactly matching EstimatePill's commit semantics.
- **Files modified:** `frontend/src/components/TaskDetailModal.tsx`
- **Commit:** `f1b4a28`

**3. [Rule 1 - Bug] useEffect-driven localTask sync hit react-hooks/set-state-in-effect lint error**
- **Found during:** Task 2.2 GREEN tsc/lint pass
- **Issue:** `useEffect(() => { setLocalTask(task); ... }, [task])` triggers cascading renders and is flagged by the eslint plugin.
- **Fix:** Replaced with the React-canonical "reset state when a prop changes" pattern: store the previously-tracked id in state, and during render, when `task.id` differs, call setters synchronously. React schedules the rerender, no extra effect needed.
- **Files modified:** `frontend/src/components/TaskDetailModal.tsx`
- **Commit:** `f1b4a28`

## Issues Encountered

### Worktree absolute-path safety
First Write to a `frontend/src/__tests__/...` test file used the `/Users/arampalli/code/misc/jarvis/frontend/...` absolute path (main repo) instead of the worktree path. The system-prompt's `<absolute-path safety>` block flags this exact failure mode. Caught immediately on the next `ls` (file appeared in main repo, not the worktree). Recovered by removing the file from the main repo and rewriting under the worktree path. All subsequent Edits/Writes used the worktree-prefixed absolute path.

### node_modules symlink
Worktree had no `frontend/node_modules`. Symlinked from the main repo (`ln -s /Users/arampalli/code/misc/jarvis/frontend/node_modules node_modules`) so vitest, tsc, and eslint could resolve dependencies. Same approach as Plan 01.

## TDD Gate Compliance

Each of the three tasks followed the canonical TDD cycle:

| Task | RED commit | GREEN commit |
|------|------------|--------------|
| 2.1 ClickToEditField | `b769425` (6 failing tests at module-resolution) | `001597d` (impl + 6/6 pass) |
| 2.2 TaskDetailModal | `9d8dabf` (7 failing tests) | `f1b4a28` (impl + 7/7 pass) |
| 2.3 QuickAddModal | `9b800a4` (4 failing tests) | `40f7e1d` (impl + 4/4 pass) |

No REFACTOR commits — each implementation is already minimal.

## Verification

- `npm test -- --run` (full suite) — **51 test files, 251 tests, all passing**
- `npx tsc --noEmit` — clean
- `npm run lint` (eslint src/) — clean
- `git diff aae62f8 -- frontend/package.json frontend/package-lock.json` — empty (T-06-SC mitigation: no new packages)
- Acceptance grep checks:
  - `grep -c "useEffect" frontend/src/components/ClickToEditField.tsx` → 2 (>= 1 ✓)
  - `grep -c "border-dashed" frontend/src/components/ClickToEditField.tsx` → 1 (>= 1 ✓)
  - `grep -c "ClickToEditField" frontend/src/components/TaskDetailModal.tsx` → 8 (>= 4 ✓)
  - `grep -c "from \"./pills\"" frontend/src/components/TaskDetailModal.tsx` → 1 ✓
  - `grep -c "Could not save changes" frontend/src/components/TaskDetailModal.tsx` → 1 ✓
  - `grep -c "runAndClose" frontend/src/components/TaskDetailModal.tsx` → 17 (matches original count ✓)
  - `grep -c "commitField" frontend/src/components/TaskDetailModal.tsx` → 14 ✓
  - `grep -c "GoalSelectPill" frontend/src/components/QuickAddModal.tsx` → 2 (>= 2 ✓)
  - `grep -c "useGoals" frontend/src/components/QuickAddModal.tsx` → 2 (>= 1 ✓)
  - `grep -c "goal_id: goalId" frontend/src/components/QuickAddModal.tsx` → 1 ✓

## Self-Check: PASSED

- All four created files exist and have non-empty content.
- All six task commits exist in `git log --oneline ce3fa28..HEAD`:
  - `b769425 test(06-02): add failing tests for ClickToEditField generic wrapper`
  - `001597d feat(06-02): implement ClickToEditField generic wrapper`
  - `9d8dabf test(06-02): add failing tests for TaskDetailModal click-to-edit fields`
  - `f1b4a28 feat(06-02): wire click-to-edit fields into TaskDetailModal`
  - `9b800a4 test(06-02): add failing tests for QuickAddModal goal-link pill`
  - `40f7e1d feat(06-02): add goal-link pill to QuickAddModal pill row`
- 251/251 frontend tests passing.
- No package-manifest changes (`git diff frontend/package.json frontend/package-lock.json` empty).

## Next Plan Readiness

Plan 03 (completion animations + Paper MCP audit) inherits:
- A fully editable TaskDetailModal — animations on this surface only need to coordinate with the existing optimistic update path (`commitField` is the integration point).
- A reusable ClickToEditField that future modals can compose.
- QuickAddModal already wires goal-link, so any future "create task with goal X" flow is one call away.

## Deferred

None. Plan 02 covered exactly what it scoped — no spillover into Plan 03.

---
*Phase: 06-tasks-ui*
*Completed: 2026-05-23*
