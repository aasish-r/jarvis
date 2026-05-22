---
phase: 04-portion-math
plan: 05
subsystem: ui
tags: [react-query, hooks, fitness, nutrition, vitest]

# Dependency graph
requires:
  - phase: 04-portion-math
    provides: "/api/fitness/meals contract returning full NutritionLogWithIngredients (Plan 04-03), MealIngredientEditForm un-scaling on mount (Plan 04-04)"
provides:
  - "useMealsByDate(date) React Query hook backed by getMeals(date)"
  - "/fitness page sources its meal list from full /api/fitness/meals payload — portion fields and ingredients flow through unmodified"
  - "Page-level integration test proving the data pipeline reaches MealIngredientEditForm intact"
affects: [fitness, nutrition, future-meal-features]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Per-date React Query hook with queryKey ['fitness','meals',date] and 30s staleTime — mirrors useFitnessDashboard"
    - "Page-level integration test: vi.mocked(api).mockResolvedValueOnce inside one test only — keeps top-level mock for siblings"

key-files:
  created:
    - frontend/src/hooks/useMealsByDate.ts
    - frontend/src/__tests__/hooks/useMealsByDate.test.tsx
  modified:
    - frontend/src/pages/Fitness.tsx
    - frontend/src/__tests__/pages/Fitness.test.tsx

key-decisions:
  - "Option A (page-local fix) chosen over extending the dashboard payload: smaller blast radius; charts/stat row stay anchored to useFitnessDashboard(today); only the meal list reads /api/fitness/meals."
  - "queryKey namespaced under ['fitness', ...] (not ['meals', ...]) so React Query DevTools group with the existing fitness queries."
  - "Test asserts on the rendered (rounded) parenthetical '(250g of 502g)' rather than the raw 501.5 — JS Math.round(501.5) === 502 matches the production code path. Source value 501.5 is preserved in the fixture and a code comment so the link to the original spec remains visible."

patterns-established:
  - "Domain-narrow data hooks: when a page needs only one slice of a composite endpoint (e.g. meal list without dashboard chart data), introduce a focused hook rather than overload the existing aggregate."

requirements-completed: [SPEC-6]

# Metrics
duration: ~10min
completed: 2026-05-20
---

# Phase 04 Plan 05: /fitness Editor Data Pipeline Fix Summary

**useMealsByDate React Query hook now sources the /fitness meal list from /api/fitness/meals — full NutritionLogWithIngredients (with prepared_total_g, consumed_g, ingredients[]) flows through to MealIngredientEditForm intact, closing Gap 1 from 04-HUMAN-UAT.md.**

## Performance

- **Duration:** ~10 min (Tasks 1-3; Task 4 is browser UAT awaiting human verification)
- **Started:** 2026-05-20T15:09Z
- **Completed (Tasks 1-3):** 2026-05-20T15:14Z
- **Tasks:** 3 of 4 (Task 4 is checkpoint:human-verify, blocking)
- **Files modified:** 4 (2 created, 2 modified)

## Accomplishments
- New `useMealsByDate(date)` hook, modelled on `useFitnessDashboard`, returns `MealsResponse` from `/api/fitness/meals` with full `NutritionLogWithIngredients` payload.
- `Fitness.tsx` no longer projects `MealSummary -> NutritionLogWithIngredients` with hardcoded `prepared_total_g: null`, `consumed_g: null`, `ingredients: []`. The meal list now passes the unmodified payload directly to `DayMealsList`.
- Removed the now-redundant secondary `useFitnessDashboard(mealDate)` call and the `mealsSource` ternary; charts and stat row remain anchored to `useFitnessDashboard(today)` — no regressions there.
- Vitest: 188 cases pass (baseline 184 + 3 hook tests + 1 page-level integration test). The new integration test proves a portioned meal with non-null `prepared_total_g`/`consumed_g` and a populated `ingredients` array reaches `MealIngredientEditForm` (parenthetical `(250g of 502g)` renders, ingredient name "paneer" visible).

## Task Commits

Each task was committed atomically:

1. **Task 1 (RED): Failing tests for useMealsByDate hook** — `1a298c9` (test)
2. **Task 1 (GREEN): Implement useMealsByDate hook** — `07901f1` (feat)
3. **Task 2: Wire useMealsByDate into Fitness.tsx** — `4870840` (feat)
4. **Task 3: Page-level integration test** — `98b6494` (test)

Task 4 (browser UAT) is blocking-human and must be replayed by the user — no commit until they confirm pass/fail of the 6 UAT items.

## Files Created/Modified

- **`frontend/src/hooks/useMealsByDate.ts`** (created) — React Query hook: `queryKey: ['fitness','meals',date]`, `queryFn: () => getMeals(date)`, `staleTime: 30_000`. Type inferred from `getMeals` signature.
- **`frontend/src/__tests__/hooks/useMealsByDate.test.tsx`** (created) — 3 cases: date arg propagates to `getMeals`, full `NutritionLogWithIngredients` shape preserved (portion fields + ingredients), per-date queryKey re-fetches on date change.
- **`frontend/src/pages/Fitness.tsx`** (modified) — Adds `useMealsByDate` import + call; removes the buggy `.map((m) => ({ prepared_total_g: null, consumed_g: null, ingredients: [], ... }))` projection; removes secondary `useFitnessDashboard(mealDate)` and `mealsSource` ternary; passes `mealsLoading ? [] : (mealDayMeals?.meals ?? [])` directly to `DayMealsList`.
- **`frontend/src/__tests__/pages/Fitness.test.tsx`** (modified) — New test: `mockResolvedValueOnce` returns one portioned meal (`prepared_total_g: 501.5`, `consumed_g: 250`, `ingredients: [paneer]`); asserts meal renders, expand opens row, Edit opens editor, parenthetical `(250g of 502g)` is shown, "paneer" ingredient visible. Adds `food_item_id: null` to fixtures (newly required by the `MealIngredient` type after Plan 04-04).

## Decisions Made

- **Option A (page-local fix), not Option B (extend dashboard payload).** Smaller blast radius, no backend changes. The dashboard payload still feeds charts and the stat row; only the meal list switches to the dedicated endpoint.
- **`mockResolvedValueOnce`, not modify the top-level `getMeals` mock.** The existing two cases ("renders Physical tab", "renders Mental placeholder") rely on `{ meals: [] }`. Using `mockResolvedValueOnce` keeps them green while the new test injects a portioned meal.
- **Assert on rendered (rounded) `(250g of 502g)`.** JS `Math.round(501.5)` is `502` (rounds half toward +∞). Asserting on `502g` matches the actual UI output. Source value `501.5` is preserved verbatim in the fixture and explained in a code comment.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 — Blocking] Added `food_item_id: null` to ingredient fixtures**
- **Found during:** Task 3 verification (`npx tsc -b`)
- **Issue:** `MealIngredient` interface (`frontend/src/types/api.ts:377-393`) requires `food_item_id: string | null`. The plan-supplied fixture sketch in Task 3 omitted it; tsc emitted `TS2741: Property 'food_item_id' is missing`.
- **Fix:** Added `food_item_id: null` to both the `useMealsByDate.test.tsx` and `Fitness.test.tsx` ingredient fixtures.
- **Files modified:** `frontend/src/__tests__/hooks/useMealsByDate.test.tsx`, `frontend/src/__tests__/pages/Fitness.test.tsx`
- **Verification:** `npx tsc -b` exits 0; full vitest suite still 188 passing.
- **Committed in:** `98b6494` (Task 3 commit) — fix applied alongside the new test rather than as a separate commit since it surfaced during the same task.

**2. [Rule 1 — Bug] DayMealsList editor opens via row-toggle then Edit click, not Edit click alone**
- **Found during:** Task 3 (initial test failed because `findByRole('button', { name: /^edit$/i })` couldn't find the button)
- **Issue:** The plan's `<read_first>` for Task 3 said "use `getByLabelText('Prepared (g)')` once the editor is open via the Edit button". But inspecting `DayMealsList.tsx:217-228` showed the meal row is collapsed by default; the Edit button only appears AFTER the row is expanded by clicking the meal title.
- **Fix:** Test now clicks the meal title first (expand) and THEN clicks Edit. Both interactions are required to mirror real user flow. (Comparable to the existing 22-case `DayMealsList.test.tsx` patterns.)
- **Files modified:** `frontend/src/__tests__/pages/Fitness.test.tsx`
- **Verification:** Test passes, captures the rendered parenthetical `(250g of 502g)` and the ingredient name.
- **Committed in:** `98b6494` (Task 3 commit)

---

**Total deviations:** 2 auto-fixed (1 blocking type-check fix, 1 bug fix on test interaction sequence)
**Impact on plan:** Both deviations were necessary to make Task 3's automated verify pass. No scope creep — both stayed within the test files Task 3 already touches.

## Issues Encountered

- Worktree spawned without `node_modules`; ran `npm install` once before the first vitest run. Standard one-time bootstrap, not a real issue.
- `make lint` from the worktree fails because the worktree has no backend `venv/` symlink; ran `ruff check backend/` and `ruff format --check backend/` directly via the main-repo venv (`/Users/arampalli/code/misc/jarvis/backend/venv/bin/ruff`). Both pass — backend has zero changes anyway. Frontend `npx eslint src/` passes clean. CI's `make lint` will run against a fresh checkout where the venv is installed via `make setup`, so this is purely a worktree-execution detail.

## Verification Gates

| Gate | Result |
|------|--------|
| `frontend/`: `npx tsc -b` | 0 (pass) |
| `frontend/`: `npx eslint src/` | 0 (pass) |
| `frontend/`: `npm test -- --run` | 188 passed / 0 failed (baseline 184 + 4 new) |
| `backend/`: `ruff check .` | All checks passed (no backend changes) |
| `backend/`: `ruff format --check .` | 253 files already formatted (no backend changes) |
| `grep -c 'prepared_total_g: null' frontend/src/pages/Fitness.tsx` | 0 (placeholder gone) |
| `grep -c 'consumed_g: null' frontend/src/pages/Fitness.tsx` | 0 (placeholder gone) |
| `grep -c 'ingredients: \[\]' frontend/src/pages/Fitness.tsx` | 0 (placeholder gone) |
| `grep -c 'useMealsByDate' frontend/src/pages/Fitness.tsx` | 2 (1 import, 1 call) |

## Pending Human Verification (Task 4)

Task 4 is `type="checkpoint:human-verify"` with `gate="blocking"`. The user must replay the 6 UAT items from `.planning/phases/04-portion-math/04-HUMAN-UAT.md` against a real backend before this plan is considered fully done:

| UAT | Description | Status |
|-----|-------------|--------|
| 1 | Editor on `/fitness` opens portioned meal with `Total (Xg of Yg) NNN kcal` parenthetical and recipe-view ingredient kcal | Pending |
| 2 | Setting `You ate (g)` to equal `Prepared (g)` roughly doubles the displayed total | Pending |
| 3 | Non-portion meal hides both inputs; `✐ split portion` link reveals them pre-filled | Pending |
| 4 | Editing only the time on a legacy NULL-portion meal leaves `prepared_total_g`/`consumed_g` NULL in the DB | Pending |
| 5 | Open → Save (no edits) → Reopen on a portioned meal preserves displayed kcal exactly | Pending |
| 6 | Typography: Inter labels, JetBrains Mono numerics, `text-text-muted` affordance link | Pending |

The orchestrator should surface a checkpoint message with the resume signal: reply `approved` if all 6 pass, otherwise list which UAT failed and what was observed.

## Next Phase Readiness

- Phase 04's UAT 1-6 are now testable in browser (data pipeline restored).
- No backend or schema changes — the fix is entirely page-local.
- No follow-up plans queued; Task 4 is the final gate before Phase 04 closes.

## Self-Check: PASSED

All 5 files claimed in this summary exist on disk; all 4 task commits (`1a298c9`, `07901f1`, `4870840`, `98b6494`) are present in git log.

---
*Phase: 04-portion-math*
*Completed (Tasks 1-3): 2026-05-20*
*Task 4 (browser UAT): pending human verification*
