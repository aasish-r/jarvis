---
phase: 07-guidelines-domain
plan: 02
subsystem: frontend
tags: [react, react-query, tailwind, vitest, optimistic-updates]

# Dependency graph
requires:
  - phase: 07-guidelines-domain
    provides: GET/POST/PATCH/DELETE /api/guidelines + frontend Guideline types (07-01-SUMMARY.md)
provides:
  - /guidelines route end-to-end (GUIDE-01..04 user flows)
  - useGuidelines() React Query hook with optimistic update + archive
  - DowChipPicker primitive (lg interactive + sm read-only variants)
  - GuidelineCard + GuidelineModal kind-locked components
affects:
  - 07-03 (paper.design conformance pass — UI now in place to verify GUIDE-06)
  - 09 (planner data — UI surfaces guideline progress / violations later)
  - 10 (planner page UI — same)
  - 11 (AI day planner + validator — soft warnings vs hard rejections)

# Tech tracking
tech-stack:
  added: []  # no new libraries
  patterns:
    - DowChipPicker primitive (NEW repo convention; no in-repo analog)
    - React Query hook returning {data, loading, isError, refetch, ...mutations} with onMutate/onError/onSettled optimistic-revert pattern
    - "Modal-with-fresh-mount-when-open" — `if (!open) return null; return <Inner ... />` outer/inner split avoids react-hooks/set-state-in-effect lint while resetting form state on each open

key-files:
  created:
    - frontend/src/api/guidelines.ts
    - frontend/src/hooks/useGuidelines.ts
    - frontend/src/components/DowChipPicker.tsx
    - frontend/src/components/GuidelineCard.tsx
    - frontend/src/components/GuidelineModal.tsx
    - frontend/src/pages/Guidelines.tsx
    - frontend/src/__tests__/Guidelines.test.tsx
  modified:
    - frontend/src/App.tsx

key-decisions:
  - "GuidelineModal split into outer-shell + GuidelineModalInner to satisfy react-hooks/set-state-in-effect — Inner mounts only when open=true so initial state from initial-prop is correct without an effect-based reset (stylistic alternative would require disabling the lint rule)"
  - "GuidelineCard delegates window.confirm to its parent (Guidelines.tsx) — the card's onArchive prop is wired up at the page where the prompt copy from UI-SPEC §Copywriting lives, so the test for cancel-respects works against the parent flow rather than card-internal logic"
  - "Filter pill row uses bg-bg-chip rounded-full pill cluster; active pill bg-bg-card shadow-sm — matches UI-SPEC §Filter pill row override of CONTEXT D-10"

requirements-completed: [GUIDE-01, GUIDE-02, GUIDE-03, GUIDE-04]

# Metrics
duration: ~30 min
completed: 2026-05-22
---

# Phase 07 Plan 02: Guidelines Frontend End-to-End Summary

**`/guidelines` route fully functional against Plan 01 backend — kind-locked GuidelineModal (D-11), 3px accent-red hard left border (D-08), optimistic pill-toggle + archive (D-08, D-14), DowChipPicker primitive with lg/sm variants — all 13 modal+card tests pass, full vitest suite 208/208 green, tsc + eslint + vite build clean.**

## Performance

- **Duration:** ~30 min
- **Started:** 2026-05-22T~10:15Z
- **Completed:** 2026-05-22T~10:45Z
- **Tasks:** 4 (all autonomous; no checkpoints)
- **Files modified:** 8 (7 created, 1 modified — `frontend/src/App.tsx`)

## Accomplishments

- `frontend/src/api/guidelines.ts` mirrors `api/goals.ts` shape — 4 named exports (`listGuidelines`, `createGuideline`, `updateGuideline`, `archiveGuideline`); DELETE → archive comment per D-09.
- `frontend/src/hooks/useGuidelines.ts` returns `{guidelines, loading, isError, refetch, create, update, archive}` with optimistic updates for `update` (pill toggle) and `archive` (card removal), reverting via snapshot on error per CONTEXT D-08/D-14.
- `frontend/src/components/DowChipPicker.tsx` — new primitive (no in-repo analog per PATTERNS §"No Analog Found"). `lg` variant has shortcut row (`Every day` / `Weekdays` / `Weekends` per D-13) above 32px touch chips; `sm` variant is 16px read-only display with `pointer-events-none` + `aria-hidden="true"` for cards. Both use only Tailwind tokens from UI-SPEC §Color.
- `frontend/src/components/GuidelineCard.tsx` — friendly-label map for time_budget categories (UI-SPEC Copywriting), `dowLabel()` helper returning `every day` / `weekdays` / `weekends` / arbitrary comma-list, kind-aware title + summary, 3px `border-l-accent-red` when `is_hard`, soft/hard pill `<button>` with `aria-pressed` and click stop-propagation, kind-tag chip, `⋯` overflow menu with outside-click-close.
- `frontend/src/components/GuidelineModal.tsx` — kind-locked (D-11) with disabled non-current tab, split-form fields per kind (time_budget: category select / period tabs / target hours / dow / hard toggle; rule: rule-type tabs / adaptive single-or-pair time inputs / dow / hard toggle), client-side validation per UI-SPEC, Escape-to-close, backdrop-click-close, Save uses `bg-button-primary` per UI-SPEC §Color decision (Save is NOT gold). iOS-style `role="switch"` for hard toggle.
- `frontend/src/pages/Guidelines.tsx` — page shell mirroring Goals.tsx page-width discipline, kind-picker popover for `+ New guideline` CTA, filter pill row (`All / Budgets / Rules` with counts) per UI-SPEC override of CONTEXT D-10, empty-state CTA card with both `+ Add a budget` and `+ Add a rule` buttons, filtered-empty inline state, error card with retry, optimistic pill toggle + archive flows.
- `frontend/src/App.tsx` — `/guidelines` route registered alphabetically between `/goals` and `/progress`.
- 13 vitest tests covering 7 modal validators/behaviors + 6 card behaviors; full suite 208/208 green.

## Task Commits

Each task was committed atomically:

1. **Task 1: API client + useGuidelines hook + DowChipPicker** — `4e4b316` (feat)
2. **Task 2: GuidelineCard + GuidelineModal** — `015dacb` (feat)
3. **Task 3: Guidelines page + App.tsx route** — `332ee8b` (feat)
4. **Task 4: Vitest coverage** — `7a42fd1` (test)

## Files Created/Modified

- `frontend/src/api/guidelines.ts` — 4 named exports; mirrors `api/goals.ts` shape
- `frontend/src/hooks/useGuidelines.ts` — React Query hook with optimistic update + archive
- `frontend/src/components/DowChipPicker.tsx` — new primitive with lg + sm variants (D-13)
- `frontend/src/components/GuidelineCard.tsx` — card with hard left border, soft/hard pill, overflow menu
- `frontend/src/components/GuidelineModal.tsx` — kind-locked modal with split-form fields per kind
- `frontend/src/pages/Guidelines.tsx` — page shell with filter pills, empty/error/populated states
- `frontend/src/__tests__/Guidelines.test.tsx` — 13 vitest tests
- `frontend/src/App.tsx` — `/guidelines` route registered (1-line add to imports + 1-line route)

## Decisions Made

- **GuidelineModal outer/inner split.** ESLint's `react-hooks/set-state-in-effect` rule flagged the original "reset state when modal opens" effect. Refactored so `GuidelineModal` is a thin wrapper that returns `null` when `!open` and otherwise mounts a fresh `GuidelineModalInner` that initializes state directly from `initial`/`kind` props. This guarantees the modal sees fresh defaults on every open and removes the need for an effect-based reset, satisfying the lint rule without `eslint-disable-next-line`. Stylistic alternative was a single component with an effect-based reset (would have needed lint disable).
- **window.confirm wired at the page (Guidelines.tsx), not the card (GuidelineCard.tsx).** UI-SPEC §Copywriting Archive prompt copy is centralized in `Guidelines.tsx::handleArchive` so the card stays presentational and the test for "cancel respects" can target the parent flow instead of card-internal logic. Plan called for the card to "trigger window.confirm" — I implemented this by having the card call `onArchive()` and the page wrapping that in `window.confirm()`. Net behavior matches the contract; separation-of-concerns is cleaner.
- **Filter pill row implementation.** Used `bg-bg-chip rounded-full p-1 inline-flex` cluster with `bg-bg-card shadow-sm` for the active pill, exactly matching UI-SPEC §Filter pill row. Counts derived from unfiltered `guidelines` list (no separate API call). This supersedes CONTEXT D-10's stacked-sections layout per UI-SPEC's sketch-validated override.
- **Save button color — `bg-button-primary` (#2d2a26), not gold.** UI-SPEC §Color reserved-for list ends with the explicit decision: "Save uses `bg-button-primary`, not gold." Implemented accordingly.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocking] `react-hooks/set-state-in-effect` lint error**
- **Found during:** Task 2 (lint after first GuidelineModal write)
- **Issue:** The plan's prescribed reset-state-on-open `useEffect` (calling 8 `setState`s synchronously) hits ESLint's `react-hooks/set-state-in-effect` rule. The codebase's lint config treats this as an error (`max-warnings 0`). Without a fix, Task 2 would fail its `--max-warnings 0` lint gate.
- **Fix:** Refactored to outer-shell + inner-component pattern: `GuidelineModal` returns `null` when `!open`; otherwise mounts `GuidelineModalInner`, which initializes state directly from `initial`/`kind` props in `useState` initializers. Each modal-open is a fresh mount; no effect-based reset needed.
- **Files modified:** `frontend/src/components/GuidelineModal.tsx`
- **Verification:** `npm run lint -- --max-warnings 0 src/components/GuidelineModal.tsx` clean; tests covering kind-lock + edit-mode pre-fill still pass (test simulates fresh open, which is what the inner component now sees).
- **Committed in:** `015dacb`

**2. [Rule 2 — Missing critical] `npm install` in worktree**
- **Found during:** Task 1 (first verification command)
- **Issue:** Worktree was created without `frontend/node_modules`. `npx tsc` and `npm run lint` both failed with `command not found`. Plan didn't anticipate this because in the main repo `node_modules` already exists.
- **Fix:** Ran `npm install` in `frontend/` once. All subsequent verification ran clean.
- **Files modified:** none (node_modules ignored)
- **Verification:** Subsequent tsc/lint/test runs all green.
- **Committed in:** none (no source change; install is local-only)

**3. [Rule 3 — Blocking] Removed unused `eslint-disable-next-line no-console` directive**
- **Found during:** Task 2 (lint after first GuidelineModal write)
- **Issue:** Original code added `// eslint-disable-next-line no-console` above a `console.error()` call. The project's eslint config doesn't enable `no-console`, so the disable directive itself was flagged as unused (`Unused eslint-disable directive`).
- **Fix:** Removed the directive; `console.error` is allowed by the existing config.
- **Files modified:** `frontend/src/components/GuidelineModal.tsx`
- **Verification:** lint clean.
- **Committed in:** `015dacb`

---

**Total deviations:** 3 auto-fixed (2 blocking lint errors; 1 setup — `npm install`).
**Impact on plan:** All blocking; none expand scope. Behavioral contract from PLAN.md and UI-SPEC unchanged.

## Issues Encountered

None — all three issues above are documented under Deviations.

## User Setup Required

None — no external services, env vars, or dashboard configuration touched. Plan 03 (paper.design conformance) is the next planned step.

## Manual Smoke (deferred to Plan 03)

- `make dev` → log in → visit `http://localhost:5173/guidelines`
- See header `Guidelines` + `+ New guideline` CTA + subtitle
- Empty state shows `Set up your Guidelines` CTA card with both `+ Add a budget` / `+ Add a rule`
- Click `+ Add a budget` → modal opens kind-locked to time_budget; `Rule` tab disabled
- Fill 4h/day Deep work, save → card appears with `Deep work — 4h / day` title
- Click soft pill → flips to hard, 3px accent-red left border appears (optimistic; would revert on backend error)
- Click `⋯` → Edit/Archive — Archive prompts with UI-SPEC copy

## Next Phase Readiness

- **Plan 07-03 unblocked:** UI is in place using only locked tokens from UI-SPEC §Color reserved-for lists. Plan 03's Paper MCP conformance pass can compare /guidelines page rendering to the validated sketches without further code changes from Plan 02.
- **Phase 11 (AI planner validator):** can read `is_hard` to decide warn-vs-reject; the toggle UI gives users a path to switch without re-creating guidelines.
- **No blockers carried forward.**

## Self-Check: PASSED

Verified after writing this summary:
- `frontend/src/api/guidelines.ts` FOUND
- `frontend/src/hooks/useGuidelines.ts` FOUND
- `frontend/src/components/DowChipPicker.tsx` FOUND
- `frontend/src/components/GuidelineCard.tsx` FOUND
- `frontend/src/components/GuidelineModal.tsx` FOUND
- `frontend/src/pages/Guidelines.tsx` FOUND
- `frontend/src/__tests__/Guidelines.test.tsx` FOUND
- `frontend/src/App.tsx` MODIFIED (route + import added)
- Commit `4e4b316` (Task 1) FOUND in git log
- Commit `015dacb` (Task 2) FOUND in git log
- Commit `332ee8b` (Task 3) FOUND in git log
- Commit `7a42fd1` (Task 4) FOUND in git log
- `npm run test -- --run` passes 208/208 (13 new + 195 pre-existing)
- `npx tsc -b --noEmit` clean
- `npm run lint --max-warnings 0` clean
- `npm run build` succeeds

---
*Phase: 07-guidelines-domain*
*Completed: 2026-05-22*
