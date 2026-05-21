---
phase: 02-unit-conversions-food-library
plan: 02
subsystem: frontend/nutrition
tags: [unit-conversions, save-for-future, ingredient-editor, frontend]
dependency_graph:
  requires: [unit-conversions-api, unit-conversions-model]
  provides: [unit-conversion-save-ui]
  affects: [ingredient-editor, details-panel]
tech_stack:
  added: []
  patterns: [extrapolation-from-bulk, conditional-api-call]
key_files:
  created: []
  modified:
    - frontend/src/types/api.ts
    - frontend/src/api/foods.ts
    - frontend/src/components/IngredientDetailsPanel.tsx
    - frontend/src/components/IngredientEditor.tsx
    - frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx
decisions:
  - Unit conversion save fires alongside food correction save (parallel, not sequential gate)
  - Grams equivalent editable in details panel so user can correct before saving
  - Skip save for trivial units (g, ml) since those are identity conversions
metrics:
  duration: 2m 51s
  completed: 2026-05-19T10:45:40Z
  tasks_completed: 2
  tasks_total: 2
  tests_added: 0
  tests_updated: 1
  files_changed: 5
---

# Phase 02 Plan 02: Frontend Unit Conversion Save Wiring Summary

Wire the "Save for future" flow to persist unit-to-gram conversions alongside kcal/macros when the user edits grams_equivalent and checks the save checkbox.

## Commits

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | Add UnitConversion types and API function | `0c62012` | types/api.ts, api/foods.ts |
| 2 | Extend DetailsPanel and wire save in IngredientEditor | `7ed3bf1` | IngredientDetailsPanel.tsx, IngredientEditor.tsx |

## What Was Built

1. **UnitConversion TypeScript types** (`frontend/src/types/api.ts`): `UnitConversionCreate` (food_name, unit, qty, grams_total) and `UnitConversionResponse` (id, food_name, unit, grams_per_unit, timestamps).

2. **saveUnitConversion API function** (`frontend/src/api/foods.ts`): POSTs to `/fitness/foods/unit-conversions`, sending the raw qty and grams_total for backend extrapolation.

3. **Editable grams_equivalent in DetailsPanel** (`frontend/src/components/IngredientDetailsPanel.tsx`): New numeric input allows users to edit grams equivalent before saving. The `canSaveAsMyFood` condition now checks the panel's local grams value, enabling the checkbox even when the original row had null grams.

4. **Unit conversion save wiring** (`frontend/src/components/IngredientEditor.tsx`): When "Save for future" fires, the handler now also calls `saveUnitConversion` if the unit is not "g" or "ml" and effective grams > 0. Uses the panel-edited grams (not just original row value) for both the kcal/100g factor calculation and the unit conversion payload.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Updated existing test for new rowPatch field**
- **Found during:** Task 2
- **Issue:** Existing test `IngredientDetailsPanel.test.tsx` expected exact rowPatch shape without grams_equivalent
- **Fix:** Added `grams_equivalent: 100` to the expected assertion (matching the test fixture's row.grams_equivalent)
- **Files modified:** frontend/src/__tests__/components/IngredientDetailsPanel.test.tsx
- **Commit:** `7ed3bf1`

## Verification Results

- `tsc --noEmit` - 0 errors
- `vitest run` - 176/176 tests pass (40 test files)
- `eslint` on modified files - clean

## Known Stubs

None - all API functions fully wired to real backend endpoints.

## Self-Check: PASSED

All files exist, all commits verified, all key patterns present in source.
