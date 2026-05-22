---
phase: 01-ingredient-editor-ui
plan: 01
subsystem: ui
tags: [react, typescript, tanstack-query, api-types, mutation-hooks]

# Dependency graph
requires: []
provides:
  - "PatchMealRequest type with full MealIngredient[] payload"
  - "usePatchMeal mutation hook for ingredient editor save"
  - "total_kcal field on PatchMealRequest for ingredient-sum persistence"
affects: [01-ingredient-editor-ui]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Mutation hooks follow usePatch<Entity> naming with useInvalidateFitness onSettled"

key-files:
  created: []
  modified:
    - "frontend/src/types/api.ts"
    - "frontend/src/hooks/useFitnessMutations.ts"

key-decisions:
  - "Reuse existing MealIngredient interface for PatchMealRequest.ingredients instead of defining new subset type"
  - "Add total_kcal to PatchMealRequest so ingredient-sum can replace stored total on save"

patterns-established:
  - "PatchMealRequest uses shared MealIngredient type for full ingredient data round-trip"

requirements-completed: [EDIT-01, EDIT-02, EDIT-03, EDIT-04, EDIT-05, EDIT-06, EDIT-07]

# Metrics
duration: 1min
completed: 2026-05-19
---

# Phase 1 Plan 01: API Type Alignment Summary

**Frontend PatchMealRequest extended with full MealIngredient[] type and usePatchMeal mutation hook for ingredient editor persistence**

## Performance

- **Duration:** 1 min
- **Started:** 2026-05-19T09:56:49Z
- **Completed:** 2026-05-19T09:58:05Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- Extended PatchMealRequest interface to accept full MealIngredient[] array (all fields: kcal, macros, grams_equivalent, confidence, source, etc.)
- Added total_kcal field to PatchMealRequest for ingredient-sum recomputation on save
- Created usePatchMeal mutation hook following established pattern with fitness query invalidation

## Task Commits

Each task was committed atomically:

1. **Task 1: Extend PatchMealRequest type and patchMeal API function** - `fb2ba41` (feat)
2. **Task 2: Create usePatchMeal mutation hook** - `c7e2ed5` (feat)

## Files Created/Modified
- `frontend/src/types/api.ts` - Extended PatchMealRequest with MealIngredient[] and total_kcal
- `frontend/src/hooks/useFitnessMutations.ts` - Added usePatchMeal hook calling PATCH /fitness/meals/{id}

## Decisions Made
- Reused existing MealIngredient interface rather than creating a new write-specific type, since the backend MealIngredientItem schema matches 1:1 with the frontend MealIngredient type
- Added total_kcal to PatchMealRequest per decisions D-03/D-04 (ingredient sum replaces stored total on save)

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered
None

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- API types and mutation hook are ready for Plan 02 to wire IngredientEditor into DayMealsList
- usePatchMeal provides the save mechanism; Plan 02 just needs to call it with ingredient data

---
*Phase: 01-ingredient-editor-ui*
*Completed: 2026-05-19*
