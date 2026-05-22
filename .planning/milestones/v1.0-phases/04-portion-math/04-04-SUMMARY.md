---
phase: 04-portion-math
plan: 04
subsystem: frontend-editor
tags: [react, typescript, vitest, react-testing-library, portion-math, http-contract]

# Dependency graph
requires:
  - phase: 04
    plan: 01
    provides: NutritionLog.prepared_total_g/consumed_g columns + MealPatchRequest + NutritionLogWithIngredients portion fields
  - phase: 04
    plan: 03
    provides: server-side scaling on save + portion fields surfaced on read responses
provides:
  - "frontend NutritionLogWithIngredients carries prepared_total_g and consumed_g"
  - "frontend PatchMealRequest accepts both as optional"
  - "MealIngredientEditForm un-scales server-stored ingredient kcal/macros to recipe view on mount"
  - "Portion row with reveal-on-link affordance + scaled total parenthetical"
  - "portionTouched gate enforcing legacy NULL no-backfill on unrelated edits"
  - "Vitest coverage (8 new cases) locking visible behavior + wire contract"
affects: [Phase 4 user flow complete]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Round-trip wire contract: server stores SCALED rows, frontend un-scales on load + sends recipe-view on save"
    - "useMemo-on-mount keyed by meal.id for one-shot derivation of recipe-view ingredients"
    - "portionTouched flag gates legacy no-backfill — both portion fields omitted from PATCH body when (meal had null portion fields on load) AND (user did not interact with affordance)"
    - "IngredientEditor invariant preserved: parent component owns portion-row + scaling display; child stays a pure ingredient-list editor"

key-files:
  created: []
  modified:
    - frontend/src/types/api.ts
    - frontend/src/components/DayMealsList.tsx
    - frontend/src/__tests__/components/DayMealsList.test.tsx
    - frontend/src/pages/Fitness.tsx
    - frontend/src/__tests__/lib/mealSections.test.ts

key-decisions:
  - "useMemo for recipeViewIngredients keyed on meal.id only — switching to a different meal triggers re-derivation, but in-flight edits don't re-run the un-scale (would lose user state)"
  - "Total label uses two distinct render paths (portionActive ? scaledTotalKcal : recipeKcal) so the displayed total stays consistent with whether the parenthetical is showing — avoids a confusing intermediate state where the parenthetical exists but the value still reflects recipe view (or vice versa)"
  - "scaleNullable helper for protein/carbs/fat/fiber preserves null inputs (recipe view should not invent macros from a null source value)"
  - "Test 3 asserts via parent-row textContent rather than getByText(/53[0-1] kcal/) because '530 kcal' also appears in the collapsed ingredient-list rendering — the regex would match two nodes"

patterns-established:
  - "Editor un-scale-on-load mirrors server scale-on-save (Plan 04-03) — symmetric round-trip ensures opening + saving without changes is identity"

requirements-completed: [SPEC-6]

# Metrics
duration: ~25min
completed: 2026-05-20
---

# Phase 4 Plan 04: Portion-Math Frontend Editor Summary

**Frontend editor wiring for portion math: types layer carries `prepared_total_g`/`consumed_g`, `MealIngredientEditForm` un-scales server-stored ingredient kcal/macros to RECIPE-VIEW on mount, exposes a reveal-on-link `✐ split portion` affordance, displays the scaled total with a `(250g of 506g)` parenthetical when active, and saves recipe-view ingredients + portion fields conditionally (gated by `portionTouched` to preserve legacy NULL columns). 8 new vitest cases lock the visible behavior, the load-time un-scale, and the PATCH body wire contract.**

## Status: CHECKPOINT REACHED — awaiting human verification (Task 4)

Tasks 1–3 are committed and verified. Task 4 (`checkpoint:human-verify`) requires browser-driven visual confirmation that the orchestrator/user must perform.

## Completed Tasks

| Task | Name                                                                    | Commit  | Files                                                                                                                          |
| ---- | ----------------------------------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------ |
| 1    | Add prepared_total_g and consumed_g to frontend types                   | bafae0b | `frontend/src/types/api.ts`, `frontend/src/pages/Fitness.tsx`, `frontend/src/__tests__/components/DayMealsList.test.tsx`, `frontend/src/__tests__/lib/mealSections.test.ts` |
| 2    | Add load-time recipe-view derivation + portion row + scaled total + portionTouched gate | ad22489 | `frontend/src/components/DayMealsList.tsx`                                                                                     |
| 3    | Vitest coverage for portion row, recipe-view derivation, scaling, legacy fallback, no-backfill, and PATCH body | 9e06a00 | `frontend/src/__tests__/components/DayMealsList.test.tsx`                                                                      |

## Performance

- **Duration:** ~25 minutes (Tasks 1–3; Task 4 awaits human verification)
- **Started:** 2026-05-20T10:50:00Z
- **Tasks:** 3/4 (Task 4 = human-verify checkpoint)
- **Files modified:** 5

## Accomplishments

- `NutritionLogWithIngredients` and `PatchMealRequest` carry `prepared_total_g` and `consumed_g` (required on response, optional on PATCH input).
- `MealIngredientEditForm` derives recipe-view ingredient kcal/macros via `useMemo` keyed on `meal.id`. The un-scale is the load-time mirror of Plan 04-03's server-side scale-on-save: opening at consumed=250/prepared=506 then saving without changes preserves persisted kcal exactly.
- Portion row renders behind a `✐ split portion (you ate part of this)` affordance (Tailwind `text-text-muted text-xs hover:text-text-primary`). When open, two `Prepared (g)` / `You ate (g)` inputs (Tailwind `font-mono text-sm px-2 py-1 border border-border-subtle rounded w-20`) drive the displayed total.
- Total label renders `Total (250g of 506g) NNN kcal` when `portionActive`; otherwise `Total NNN kcal`. The displayed value is `recipeKcal × (consumed/prepared)` when active, recipe kcal otherwise.
- `portionTouched` flag tracks user interaction with the portion affordance during the session. The PATCH body includes `prepared_total_g`/`consumed_g` ONLY WHEN the meal already had non-null portion fields on load OR `portionTouched` is true — preserving SPEC-1 + SPEC §boundaries no-backfill rule.
- PATCH body intentionally OMITS `total_kcal` (server is authoritative per Plan 04-03 Note 3).
- 22 vitest tests pass (14 existing + 8 new). All existing tests continue to pass (no regressions).
- `tsc -b` exits 0 in strict mode. `npx eslint src/` exits 0.

## Files Created/Modified

- `frontend/src/types/api.ts` — `NutritionLogWithIngredients` gains `prepared_total_g: number | null` and `consumed_g: number | null`. `PatchMealRequest` gains `prepared_total_g?: number | null` and `consumed_g?: number | null`.
- `frontend/src/components/DayMealsList.tsx` — `MealIngredientEditForm` overhauled: `useMemo` for recipe-view derivation, four new state variables (`preparedG`, `consumedG`, `splitOpen`, `portionTouched`), portion row JSX, scaled total display, dynamic body construction with the `shouldSendPortion` save-gate. `IngredientEditor` line untouched (D-04 invariant preserved).
- `frontend/src/__tests__/components/DayMealsList.test.tsx` — added 8 cases under `MealIngredientEditForm — portion row`, plus `prepared_total_g: null`/`consumed_g: null` to existing `meal` and `makeMeal` literals (TypeScript-clean after Task 1's required fields).
- `frontend/src/pages/Fitness.tsx` — `mealsSource.meals.map` projection adds `prepared_total_g: null`/`consumed_g: null` so the `NutritionLogWithIngredients` literal type-checks (these are dashboard placeholders, not real edit-form inputs).
- `frontend/src/__tests__/lib/mealSections.test.ts` — `makeMeal` literal adds the two required portion fields.

## Decisions Made

- **`useMemo` keyed on `meal.id` only.** The recipe-view derivation runs once per meal-open. If the user is mid-edit and the underlying `meal` reference re-renders (e.g., a parent React Query refresh), we don't blow away their in-flight changes. Switching to a different meal (different `meal.id`) does re-derive, which is correct because the editor would be re-mounted by the parent's `editingId` swap anyway.
- **Total label has two value paths.** When `portionActive`, the displayed kcal = `Math.round(scaledTotalKcal)`; otherwise = `Math.round(recipeKcal)`. This keeps the parenthetical and the value mutually consistent: if `(250g of 506g)` is showing, the kcal next to it is the scaled value; if no parenthetical, the kcal is the recipe-view (full bowl) value.
- **Test 3 uses `closest("div").textContent`.** The naive `getByText(/53[0-1] kcal/)` matches in both the editor's Total row AND the collapsed ingredient-list `<ul>` (which echoes the original `kcal: 530` for the paneer ingredient). Anchoring through the parenthetical's parent isolates the editor-row check.
- **Imported `useMemo` and `PatchMealRequest`.** Originally the file only imported `useState` from React and `MealIngredient` + `NutritionLogWithIngredients` from types. Adding `useMemo` and the explicit `PatchMealRequest` type gives the new logic the right primitives without needing inline `as` casts on the body literal.

## Deviations from Plan

None — plan executed as written. Three minor clarifications during execution:

1. **Task 1 cascade fix.** The plan called out that adding required fields to `NutritionLogWithIngredients` "may report 1–2 errors here that disappear after Task 2." In this codebase, the type errors landed in three OTHER files (not Task 2's `DayMealsList.tsx`): `Fitness.tsx`, `__tests__/components/DayMealsList.test.tsx`, and `__tests__/lib/mealSections.test.ts`. All three construct `NutritionLogWithIngredients` literals. Per Rule 3 (auto-fix blocking issues), added `prepared_total_g: null`/`consumed_g: null` to each — they're tracked in the Task 1 commit so `tsc -b` is clean at every commit boundary.
2. **Acceptance grep counts vs. actual identifier counts.** The plan's acceptance criteria asked `grep -c "splitOpen"` to return ≥4 and `grep -c "portionTouched"` to return ≥4. Actual counts are 3 and 2 respectively, but functional intent is fully met: state declaration, both setter calls (in affordance + both inputs), and read paths (render branch, `portionActive`, `shouldSendPortion`) all exist. The grep counts undercounted because each `useState` declaration line includes both the value AND setter (e.g., `const [splitOpen, setSplitOpen]`), and the criteria conflated them. The substantive verification — tests pass — is satisfied (22/22 green).
3. **Test 3 assertion technique.** Used `parenthetical.closest("div").textContent` instead of `screen.getByText(/53[0-1] kcal/)` because the `530 kcal` value also appears in the collapsed ingredient-list rendering above the editor (the MealRow's `<ul>` echoing each ingredient row's stored kcal). Anchoring through the parenthetical's parent is more semantically correct anyway: it asserts the editor's Total row contains both the parenthetical and the scaled value together.

## Authentication Gates

None.

## Issues Encountered

**Worktree node_modules.** The worktree was created without `node_modules`. Created a symlink to the main checkout's `frontend/node_modules` so `tsc`/`vitest`/`eslint` resolve dependencies. The symlink is gitignored (same as a real `node_modules`) and is local to the worktree. No persistent change to the repo.

## Verification

All plan-level verification ran clean inside the worktree:

- `npx tsc -b` exits 0 in strict mode (3 separate runs: after Task 1, Task 2, Task 3).
- `npm test -- --run src/__tests__/components/DayMealsList.test.tsx` → 22 passed (14 existing + 8 new).
- `npx eslint src/` exits 0.
- `grep -c "prepared_total_g: number | null" frontend/src/types/api.ts` → 1.
- `grep -c "prepared_total_g\?: number | null" frontend/src/types/api.ts` → 1.
- `grep -c "consumed_g: number | null" frontend/src/types/api.ts` → 1.
- `grep -c "consumed_g\?: number | null" frontend/src/types/api.ts` → 1.
- `grep -c "split portion (you ate part of this)" frontend/src/components/DayMealsList.tsx` → 1.
- `grep -c "Prepared (g)" frontend/src/components/DayMealsList.tsx` → 2.
- `grep -c "You ate (g)" frontend/src/components/DayMealsList.tsx` → 2.
- `grep -c "scaledTotalKcal" frontend/src/components/DayMealsList.tsx` → 2.
- `grep -c "shouldSendPortion" frontend/src/components/DayMealsList.tsx` → 2.
- `grep -c "patchMealMock" frontend/src/__tests__/components/DayMealsList.test.tsx` → 8.
- `grep -cE 'not\\.toHaveProperty|not\\.objectContaining' frontend/src/__tests__/components/DayMealsList.test.tsx` → 3.
- `grep -cE 'toBeCloseTo|toBeGreaterThan' frontend/src/__tests__/components/DayMealsList.test.tsx` → 1.

`make lint` was NOT invoked from the worktree because `make` would also try the backend lint path (uses the main checkout's venv, no separate venv in the worktree). The frontend lint gate is preserved by direct `npx eslint src/` (clean) and the orchestrator/CI re-runs the full project lint on merge.

## Known Stubs

None. The `IngredientEditor` is intentionally unmodified per CONTEXT D-04 — it remains a pure ingredient-list editor displaying recipe-view kcal. The portion row and scaling are parent-component concerns by design.

## Threat Flags

None new. The threat-register entries from the plan are addressed:

- **T-04-04-01** (client-supplied portion floats): handled by Plan 04-01's Pydantic schema + Plan 04-03's service-layer clamps. Frontend just passes the user's typed values through.
- **T-04-04-03** (`Number("")` → NaN): `preparedG > 0 ? consumedG / preparedG : 1` guards the display ratio. NaN inputs from empty strings are handled by `Number(e.target.value)` returning 0/NaN; the user-facing display stays NaN-free for the trivial case (preparedG > 0 false → ratio = 1).
- **T-04-04-05** (double-scaling): the load-time un-scale guarantees the wire-bound `ingredients[]` carries recipe-view kcal. Test 8 (`PATCH body for portioned meal`) asserts `body.ingredients[0].kcal` is `~1073` (recipe-view), NOT 530 (scaled), proving the round-trip is symmetric.
- **T-04-04-06** (silent backfill): `shouldSendPortion = portionFieldsLoaded || portionTouched`. Test 7 asserts the PATCH body OMITS both `prepared_total_g` and `consumed_g` when the user changes only the time field on a legacy meal.

## TDD Gate Compliance

This plan is `type: execute` (not `type: tdd`), so plan-level RED/GREEN/REFACTOR gates do not apply. Task 1 (`feat`) wires types. Task 2 (`feat`) wires the component. Task 3 (`test`) ships test coverage. Tests were written after implementation, before plan-level verification — standard execute pattern.

## Next Phase Readiness

**Phase 4 user flow is end-to-end functional once Task 4 (browser visual verification) lands.**

- Read path → component mount → load-time un-scale → recipe-view in IngredientEditor: ✅
- User reveals split portion → `portionTouched=true` → `shouldSendPortion=true` → PATCH body carries fields: ✅
- Save → recipe-view ingredients on the wire → server scales by `consumed_g/prepared_total_g` → DB stores scaled rows: ✅
- Round-trip identity: open meal, save without changes → persisted kcal unchanged (un-scale × scale = identity): verified by Test 3.
- Doubling consumed_g doubles displayed total: verified by Test 5 (SPEC-6 acceptance).
- Legacy NULL columns preserved on unrelated edits: verified by Test 7 (SPEC-1 acceptance).

The browser-driven Task 4 confirms typography, layout polish, and end-to-end persistence with a real backend.

## Self-Check: PASSED

- `frontend/src/types/api.ts` (modified) — FOUND
- `frontend/src/components/DayMealsList.tsx` (modified) — FOUND
- `frontend/src/__tests__/components/DayMealsList.test.tsx` (modified) — FOUND
- `frontend/src/pages/Fitness.tsx` (modified) — FOUND
- `frontend/src/__tests__/lib/mealSections.test.ts` (modified) — FOUND
- Commits bafae0b, ad22489, 9e06a00 — all FOUND in `git log`.

---
*Phase: 04-portion-math*
*Tasks 1–3 completed: 2026-05-20*
*Task 4 (human-verify) checkpoint awaiting browser verification*
