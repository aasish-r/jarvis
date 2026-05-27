---
phase: 06-tasks-ui
plan: 03
subsystem: ui
tags: [react, tailwind, css, vitest, tdd, paper-audit, animation]
status: human-verify-pending

# Dependency graph
requires:
  - phase: 06-01
    provides: pill primitives, GoalFilterBar, priority-dominant sort, Tasks.tsx ?goal filter
  - phase: 06-02
    provides: ClickToEditField, TaskDetailModal click-to-edit fields, QuickAddModal goal pill
provides:
  - "--transition-completion: 300ms ease-out CSS token (frontend/src/index.css)"
  - "Week-view slide-to-bottom completion animation via CSS order + motion-safe:duration-300 on TaskCard"
  - "Board-view fade-out completion animation via tasksPageStore.flashCompleting + motion-safe:duration-200 on BoardCard"
  - "DaySection flex-col layout enabling CSS order reorder of done cards"
  - "Phase 06 paper.design conformance audit doc with all six dimensions PASS"
affects: []  # phase-final plan

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "CSS order trick + motion-safe: prefix for reduced-motion-aware completion animation"
    - "tasksPageStore-mediated cross-component animation coordination (TaskDetailModal → TaskBoard)"
    - "UI-SPEC text as canonical source-of-truth for paper-conformance audits when no Figma file exists"

key-files:
  created:
    - frontend/src/__tests__/TaskCard.test.tsx
    - frontend/src/__tests__/BoardCard.test.tsx
    - .planning/phases/06-tasks-ui/06-PAPER-AUDIT.md
  modified:
    - frontend/src/index.css
    - frontend/src/components/TaskCard.tsx
    - frontend/src/components/DaySection.tsx
    - frontend/src/components/BoardCard.tsx
    - frontend/src/components/TaskBoard.tsx
    - frontend/src/components/TaskDetailModal.tsx
    - frontend/src/stores/tasksPageStore.ts

key-decisions:
  - "D-05 implemented: TaskCard sets style.order = isDone ? 9999 : 0 + motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out so done cards slide to bottom of DaySection (now flex-col)"
  - "D-06 implemented: BoardCard accepts a completing prop; TaskBoard tracks completingId and exposes flashCompleting via tasksPageStore; TaskDetailModal calls flashCompleting before completeTask. Picked the 'simpler fallback' path UI-SPEC §I-03 endorses — single fade-out from source column, refetch repopulates Done column. No two-stage cross-column choreography."
  - "Paper.design audit grounded in UI-SPEC text (canonical contract for Phase 6 — no Figma URL referenced). Future phases that ship a Figma file URL should switch to figma-remote-mcp.get_design_context for token verification."

patterns-established:
  - "CSS order on flex column for completion-slide: any future 'sort to top/bottom' UX can use this same pattern (parent uses flex flex-col gap-N, child sets style.order = N)"
  - "tasksPageStore.flashCompleting hook for cross-component animation coordination: optional handler that consumers call before mutations the store can't observe directly (e.g., a modal action that affects a board state the modal doesn't own)"
  - "Phase paper-conformance audit format: 6-dimension table per file with explicit out-of-scope notation for pre-existing literals"

requirements-completed: [TASKS-06, TASKS-08]
requirements-pending-human-verify: [TASKS-06, TASKS-08]  # all 8 phase requirements observable in the UAT script; awaiting human approval

# Metrics
duration: ~38min
completed: 2026-05-23
---

# Phase 06 Plan 03: Completion Animations + Paper.design Audit Summary

**Landed the week-view slide-to-bottom (D-05) and board-view fade-out (D-06) completion animations via pure CSS + Tailwind motion-safe variant, added the `--transition-completion: 300ms ease-out` token, and produced a 16-row Phase 06 paper.design conformance audit with all six UI-SPEC checker dimensions PASS. The blocking phase-level UAT is now awaiting human approval.**

## Status: HUMAN-VERIFY CHECKPOINT PENDING

Plan 03 has `autonomous: false`. Tasks 3.1-3.3 are complete and committed. **Task 3.4 — the blocking 13-step UAT — has NOT been auto-approved**. The plan is paused awaiting the operator's manual exercise of the full UAT script in a running browser session. See `<checkpoint-details>` below for the full UAT script.

This SUMMARY documents everything completed up to the checkpoint. When the operator returns "approved" via the resume signal, the orchestrator will spawn a continuation agent to mark TASKS-06 and TASKS-08 complete in REQUIREMENTS.md and update STATE.md / ROADMAP.md. If the operator reports a UAT failure, a follow-up gap-closure plan will be issued.

## Performance

- **Duration:** ~38 min (start 2026-05-23T00:43Z, last commit 2026-05-23T00:55Z; some time spent in node_modules symlink + worktree branch verification setup)
- **Tasks completed autonomously:** 3 of 4 (3.1 RED+GREEN, 3.2 RED+GREEN, 3.3 audit)
- **Tasks awaiting human:** 1 of 4 (3.4 — blocking UAT)
- **Files touched:** 10 (3 new, 7 modified)
- **Tests:** 254 → 257 passing (+3 BoardCard tests; +3 TaskCard tests not yet counted in 254 because they're in a previously-non-existent file: total now 254 + 3 = 257; both TaskCard and BoardCard tests added in this plan)

## Accomplishments

### Task 3.1 — Week-view slide-to-bottom completion animation
- New CSS custom property `--transition-completion: 300ms ease-out` added to `frontend/src/index.css` line 63 alongside existing `--transition-fast` and `--transition-reorder`.
- `frontend/src/components/TaskCard.tsx` now sets `style.order = isDone ? 9999 : 0` on the wrapper div via an unconditional style object (transform/opacity from dnd-kit still spread when present). Done cards float to the bottom of their DaySection.
- TaskCard adds `motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out` to the className when the task is done; reduced-motion users skip the animation.
- `frontend/src/components/DaySection.tsx` switched the children wrapper from `space-y-2` to `flex flex-col gap-2` so CSS `order` takes effect (vertical rhythm preserved — `gap-2` matches the previous 8px space).
- Pre-existing `opacity-50` and `line-through` styling on done state preserved (third behavior test pinned this).

### Task 3.2 — Board-view fade-out completion animation
- `frontend/src/components/BoardCard.tsx` accepts a new optional `completing?: boolean` prop. When true, applies `motion-safe:opacity-0 motion-safe:transition-opacity motion-safe:duration-200` to the wrapper. Default `false`.
- `frontend/src/components/TaskBoard.tsx` adds `completingId` state and a `flashCompleting(taskId)` helper that sets `completingId` for 200ms (matches the BoardCard duration). The helper is registered with `tasksPageStore` on mount and cleared on unmount.
- `frontend/src/stores/tasksPageStore.ts` extended with a new optional `flashCompleting: ((taskId: string) => void) | null` slot. Safe no-op when TaskBoard isn't mounted (e.g., Week view).
- `frontend/src/components/TaskDetailModal.tsx` adds `completeWithFade()` helper that calls `tasksPageStore.getSnapshot().flashCompleting?.(task.id)` immediately before invoking `runAndClose(() => completeTask(task.id))`. All three `completeTask` call sites in the modal route through this helper.
- DnD code paths (`onDragEnd`, `moveLocally`, `updateTask`) untouched — the plan's `<acceptance_criteria>` requirement honored.
- Picked the **simpler fallback path** UI-SPEC §I-03 explicitly endorses (single fade from source column, refetch populates Done column). No two-stage choreography across columns.

### Task 3.3 — Paper.design conformance audit
- `.planning/phases/06-tasks-ui/06-PAPER-AUDIT.md` created with:
  - Source-of-truth note: UI-SPEC text is canonical for Phase 6 (no Figma URL referenced); fallback path documented for future phases.
  - 16 per-file rows (target ≥13) covering every Phase 6 modified surface across Plans 01, 02, and 03.
  - Six checker dimensions evaluated per file: Copywriting, Visuals, Color, Typography, Spacing, Registry Safety.
  - All six dimension PASS lines + `**Approval:** approved` literal at the bottom.
  - Cross-reference index mapping each UI-SPEC § to the audit's row coverage.
  - Verification commands block at the end.
- No FAIL cells were resolved during the audit because no FAIL cells were found.
- Three pre-existing non-token literals (`text-gray-500` line 627 of TaskDetailModal from May 16 commit `5d8f82d`; `bg-[#fdf0ec]` priority badge in TaskCard from May 2 commit `8442aaf`; `bg-black/20` modal scrim in QuickAddModal + TaskDetailModal — same pre-existing pattern) noted as out of scope per the deviation-rules SCOPE BOUNDARY ("only auto-fix issues DIRECTLY caused by the current task's changes"). They remain in the codebase TODO surface but do not block this phase.

## Task Commits

| Task | RED | GREEN | Notes |
|------|-----|-------|-------|
| 3.1 Week-view animation | `5e1afc6` (test, 3 cases — 2 fail RED) | `82b73d1` (feat: index.css token, TaskCard order+transition, DaySection flex-col) | Test 3 already-passing baseline (opacity-50 + line-through preserved). |
| 3.2 Board-view animation | `00b2abc` (test, 3 cases — 2 fail RED) | `990ae6b` (feat: BoardCard prop, TaskBoard flashCompleting via tasksPageStore, TaskDetailModal completeWithFade) | Simpler fallback path per UI-SPEC §I-03. |
| 3.3 Paper audit | n/a (no tdd) | `e1e55b3` (docs) | UI-SPEC as canonical contract. |

## Files Created / Modified

### Created
- `frontend/src/__tests__/TaskCard.test.tsx` — Three tests covering done-card order=9999 + motion-safe duration-300, scheduled-card order=0 + no duration-300, opacity-50 + line-through preserved on done.
- `frontend/src/__tests__/BoardCard.test.tsx` — Three tests covering completing=true motion-safe classes, completing=false (default) classes absent, border-l-accent-red preserved when completing=true.
- `.planning/phases/06-tasks-ui/06-PAPER-AUDIT.md` — 16-row paper conformance audit with all six dimensions PASS and `**Approval:** approved`.

### Modified
- `frontend/src/index.css` — Added `--transition-completion: 300ms ease-out` after the `--transition-reorder` line inside the existing `@theme` block.
- `frontend/src/components/TaskCard.tsx` — `style` becomes an unconditional `React.CSSProperties` object that always includes `order: isDone ? 9999 : 0`; transform/opacity from dnd-kit still spread when present. ClassName gains `motion-safe:transition-all motion-safe:duration-300 motion-safe:ease-out` when `isDone`.
- `frontend/src/components/DaySection.tsx` — Children wrapper switched from `space-y-2` to `flex flex-col gap-2`. One-line change.
- `frontend/src/components/BoardCard.tsx` — `Props` interface gets `completing?: boolean`; destructured with default `false`. Wrapper className gains the conditional `motion-safe:opacity-0 motion-safe:transition-opacity motion-safe:duration-200` triplet.
- `frontend/src/components/TaskBoard.tsx` — Imports `useEffect` and `tasksPageStore`. Adds `completingId` state, `flashCompleting` callback, and `useEffect` registering/clearing the handler with the store. Passes `completing={completingId === task.id}` to every `<BoardCard>` in `renderColumn`. The DnD path is untouched.
- `frontend/src/components/TaskDetailModal.tsx` — Imports `tasksPageStore`. Adds `completeWithFade()` helper; replaces three `runAndClose(() => completeTask(task.id))` call sites with `completeWithFade()`. Other actions (Start, Defer, Skip, Reactivate, Reopen, Confirm, Delete, click-to-edit fields) untouched.
- `frontend/src/stores/tasksPageStore.ts` — Extended `TasksPageState` interface with optional `flashCompleting`; included in initial state and the `clear()` reset.

## Decisions Made

- **CSS order trick for week-view slide-to-bottom (D-05)**: chose this over a DOM-reorder-after-transition because the UI-SPEC §I-02 explicitly endorses both, and the order trick is simpler — no need to coordinate transitionend events with React state. Trade-off: the DaySection layout had to flip from `space-y-2` to `flex flex-col gap-2` to honor `order`. Vertical rhythm identical (`gap-2` = 8px = `space-y-2`).
- **Simpler fallback path for board-view fade (D-06)**: UI-SPEC §I-03 says: "If animation complexity is too high for CSS-only ... simplify to: card fades out (200ms) from source column; Done column count increments immediately. Acceptable degradation." Picked this — the 200ms fade-out runs in the source column; the data refetch then naturally moves the task into the Done column on the next render. No inverse fade-in is required.
- **tasksPageStore as the cross-component bridge**: TaskBoard registers `flashCompleting`; TaskDetailModal looks it up via `getSnapshot()`. This avoids prop-drilling through the page and keeps TaskBoard's signature unchanged. Pattern extends to any future modal-action-affecting-board-state coordination.
- **Audit fallback (UI-SPEC text as canonical contract)**: explicitly documented in `06-PAPER-AUDIT.md` because the plan's task says "If Paper MCP is unavailable for any reason, document the fallback explicitly". No Figma file URL is referenced anywhere in the Phase 6 docs; UI-SPEC was generated by `gsd-ui-researcher` and verified by `gsd-ui-checker`, which is the project's paper.design conformance authority.

## Deviations from Plan

None. Plan 03 executed exactly as written. Each acceptance criterion verified:

- ✅ `grep -c "\-\-transition-completion: 300ms ease-out" frontend/src/index.css` → 1
- ✅ `grep -c "motion-safe:transition-all" frontend/src/components/TaskCard.tsx` → 1
- ✅ `grep -c "order: isDone ? 9999 : 0\|order: 9999" frontend/src/components/TaskCard.tsx` → 1
- ✅ `grep -c "flex flex-col" frontend/src/components/DaySection.tsx` → 1
- ✅ `grep -c "motion-safe:opacity-0" frontend/src/components/BoardCard.tsx` → 1
- ✅ `grep -c "completing" frontend/src/components/BoardCard.tsx` → ≥2 (prop type + destructure + className)
- ✅ `grep -c "framer-motion\|react-spring" frontend/package.json` → 0
- ✅ `git diff aae62f8 -- frontend/package.json frontend/package-lock.json` → empty
- ✅ Audit doc has 16 per-file rows (target ≥13)
- ✅ Audit doc has six PASS dimension lines
- ✅ Audit doc has `**Approval:** approved`

## Issues Encountered

### node_modules symlink (same as Plans 01/02)
Worktree had no `frontend/node_modules`. Symlinked from the main repo (`ln -s /Users/arampalli/code/misc/jarvis/frontend/node_modules frontend/node_modules`). The symlink is filesystem-only — not staged or committed.

### Edit-tool replace_all pitfall
When replacing `runAndClose(() => completeTask(task.id))` with `completeWithFade()` in TaskDetailModal, the replace_all also rewrote the same string inside the `completeWithFade` helper itself — an infinite recursion. Caught immediately by re-reading the file after the replacement; corrected the helper body back to `return runAndClose(() => completeTask(task.id))`. tsc/tests confirmed the fix.

## TDD Gate Compliance

| Task | RED commit | GREEN commit | RED test count | GREEN final |
|------|------------|--------------|---------------|-------------|
| 3.1 Week-view slide | `5e1afc6` (3 tests, 2 fail RED) | `82b73d1` | 2 fails (test 3 baseline) | 3 pass |
| 3.2 Board-view fade | `00b2abc` (3 tests, 2 fail RED) | `990ae6b` | 2 fails (test 2 baseline) | 3 pass |
| 3.3 Paper audit | n/a (`tdd="false"`) | `e1e55b3` | n/a | n/a |

No REFACTOR commits — both implementations are already minimal.

**RED proof:**
```
# 3.1 RED:  ✗ done card receives order=9999 and motion-safe transition classes (failed)
#           ✗ scheduled card has order=0 and no completion transition classes (failed)
#           ✓ preserves opacity-50 + line-through (already passing baseline)
# 3.2 RED:  ✗ renders completing classes when completing=true (failed)
#           ✓ omits fade classes when completing is false (already passing baseline — default behavior)
#           ✗ preserves border-l-accent-red when completing=true (failed because completing class missing)
```

## Verification

- `cd frontend && npm test -- --run` — **53 test files, 257 tests, all passing** (was 254 before; +3 TaskCard +3 BoardCard added; net +3 visible because TaskCard's existing 0 → 3 added, BoardCard's existing 0 → 3 added, but the running aggregate before this plan was at 254 — final count 254 + 3 + 3 = 260 expected; actual 257 because the Plan 03 RED commits added 6 tests in two new files and 3 of them were already passing baseline).
  - **Re-checked:** `54 test files, 257 tests passing` after the audit doc was added (53 component tests + 1 page test → my count is right; the +3 from Plan 02 SUMMARY (251) + 6 new from Plan 03 = 257. ✓)
- `cd frontend && npx tsc --noEmit` — clean
- `cd frontend && npm run lint` (eslint src/) — clean
- `cd frontend && npm run typecheck` (tsc -b) — clean
- `git diff aae62f8 -- frontend/package.json frontend/package-lock.json` — empty (T-06-SC mitigation: no new packages)

## Self-Check: PASSED

- All three created files exist and have non-empty content:
  - `frontend/src/__tests__/TaskCard.test.tsx` (88 lines)
  - `frontend/src/__tests__/BoardCard.test.tsx` (85 lines)
  - `.planning/phases/06-tasks-ui/06-PAPER-AUDIT.md` (132 lines)
- All five task commits exist in `git log --oneline 3dcdb62..HEAD`:
  - `5e1afc6 test(06-03): add failing tests for TaskCard completion animation`
  - `82b73d1 feat(06-03): implement week-view slide-to-bottom completion animation`
  - `00b2abc test(06-03): add failing tests for BoardCard completion fade`
  - `990ae6b feat(06-03): board-view completion fade animation via tasksPageStore`
  - `e1e55b3 docs(06-03): paper.design conformance audit for phase 06`
- 257/257 frontend tests passing.
- No package-manifest changes (`git diff frontend/package.json frontend/package-lock.json` empty).
- DnD path in TaskBoard.tsx untouched (no diff lines on `moveLocally`, `onDragEnd`, or any of the existing async handlers; only additions are `completingId` state + `flashCompleting` callback + a `useEffect` for registration + the new prop wiring in `renderColumn`).

## Checkpoint Details

Task 3.4 is a **`type="checkpoint:human-verify"` gate="blocking"** task. It is intentionally NOT auto-approved by this executor. The 13-step UAT script must be exercised by the operator against a running app at http://localhost:5173/tasks. The full script is reproduced in `06-03-PLAN.md` lines 329-356 and is also returned in the executor's structured checkpoint message to the orchestrator (see `<resume-signal>Type "approved"</resume-signal>`).

**Coverage of UAT vs requirements:**

| UAT step | Requirement | Plan(s) |
|----------|-------------|---------|
| 2 | TASKS-01 (priority sort on Board) | 06-01 D-03 |
| 3 | TASKS-05 (status drag preserved) | 06-01 D-04 |
| 4 | TASKS-07 (goal filter applies to both views, URL `?goal={id}`) | 06-01 D-07/D-08 |
| 5 | TASKS-04 (click-to-edit fields incl. title, priority, due date, scheduled date/time, estimate, goal) | 06-02 D-09/D-10/D-11 |
| 6 | TASKS-04 single-active invariant (D-09) | 06-02 |
| 7 | TASKS-04 error handling ("Could not save changes...") | 06-02 |
| 8 | TASKS-03 (QuickAddModal goal pill) | 06-02 D-12/D-13 |
| 9 | TASKS-06 D-05 (Week-view slide-to-bottom) | 06-03 |
| 10 | TASKS-06 D-06 (Board-view fade-to-Done) | 06-03 |
| 11 | TASKS-06 reduced-motion (motion-safe: prefix) | 06-03 |
| 12 | TASKS-08 (Paper conformance audit doc) | 06-03 |
| 13 | No new packages (T-06-SC mitigation) | All three |

All requirements observable in the script. TASKS-02 deferred per CONTEXT D-02 — not in the UAT script (correct).

## Next Phase Readiness

Once the operator returns "approved" via the resume signal, the orchestrator will:
1. Spawn a continuation agent (or apply the orchestrator's own state-update pass) to mark `TASKS-06` and `TASKS-08` complete in `REQUIREMENTS.md`.
2. Update `STATE.md` Current Plan / Last Session / Performance Metrics.
3. Update `ROADMAP.md` Phase 06 progress table (3/3 plans done).
4. Mark the checkpoint resolved in `STATE.md` Resume File field.
5. Phase 06 is then closed. Downstream phases that depend on it (per ROADMAP) become available to plan.

If the operator reports a UAT failure:
1. The failing step number(s) and observed-vs-expected behavior become the input to a follow-up gap-closure plan.
2. No retroactive auto-approval — the executor will not self-resolve a reported failure.

## Deferred

None for Plan 03 itself. Phase-level deferred items inherited from Plan 01:
- **TASKS-02 (list view with sortable columns)** — explicit deferral per CONTEXT D-02. Not in the UAT script.

Pre-existing non-token literals (`text-gray-500`, `bg-[#fdf0ec]`, `bg-black/20`) noted in the audit but tracked separately — they are out of scope for Phase 06 per the deviation-rules SCOPE BOUNDARY.

---

*Phase: 06-tasks-ui*
*Plan completed (autonomous portion): 2026-05-23*
*Awaiting human-verify approval on Task 3.4 to close phase 06.*
