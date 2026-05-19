# Phase 1: Ingredient Editor UI - Context

**Gathered:** 2026-05-19
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace the flat `MealEditForm` (name/kcal/time/cheat) with the existing `IngredientEditor` component for confirmed meals. Users see all ingredients with editable qty/unit/grams/kcal/macros, can add/remove ingredients, and total kcal recomputes from the ingredient sum.

</domain>

<decisions>
## Implementation Decisions

### Editor Entry Point
- **D-01:** Replace `MealEditForm` entirely with `IngredientEditor` — no toggle between flat/detailed. The flat form only exists because ingredients weren't wired up yet; there's no use case for editing only the total without seeing ingredients.
- **D-02:** The "Edit" button in `MealRow` (DayMealsList.tsx:248) should render `IngredientEditor` in place of the current flat form.

### Total Kcal Recomputation
- **D-03:** When ingredient kcals change, total_kcal auto-recomputes as sum of ingredient kcals. This is the core value proposition — no manual total override is preserved once ingredient editing is active.
- **D-04:** For meals where ingredient sum doesn't match the stored total_kcal, the ingredient sum wins on save. The old manual total is replaced.

### Save/Persist Behavior
- **D-05:** Explicit "Save" button to persist all ingredient changes to the backend (not auto-save on blur). Mirrors the existing `MealEditForm` pattern of editing locally, then committing.
- **D-06:** Backend API: PATCH `/api/nutrition/{meal_id}` extended to accept an `ingredients` array. Service replaces all ingredients for that meal in one transaction.

### Meals Without Ingredients
- **D-07:** Confirmed meals with no ingredient breakdown show an empty ingredient list with "Add ingredient" affordance. No special prompt — user adds items manually if they want to break down the meal.

### Claude's Discretion
- Layout/grid sizing of ingredient fields within the editor row
- Whether to keep the time/cheat fields alongside the ingredient editor or in a separate section
- Error handling UX for invalid numeric inputs

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Requirements
- `.planning/REQUIREMENTS.md` — EDIT-01 through EDIT-08 define the exact features for this phase
- `.planning/ROADMAP.md` §Phase 1 — Success criteria and goal statement

### Existing Implementation
- `frontend/src/components/IngredientEditor.tsx` — Full ingredient editing component (already built, used in pending-meal flow)
- `frontend/src/components/IngredientDetailsPanel.tsx` — Macro editing + "save as my food" panel
- `frontend/src/components/DayMealsList.tsx` — Current confirmed-meal list; contains `MealEditForm` to be replaced
- `frontend/src/hooks/useFoodsSearch.ts` — Food autocomplete hook (already used by IngredientEditor)
- `frontend/src/api/foods.ts` — `saveUserFoodCorrection` API call
- `frontend/src/types/api.ts` — `MealIngredient` and `NutritionLogWithIngredients` types

### Backend
- `backend/app/domains/nutrition/` — Nutrition domain (service, router, schemas, models)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `IngredientEditor`: Complete component with food autocomplete, qty/unit/kcal editing, add/remove rows, expandable details panel. Only needs a wrapper to handle save-to-backend.
- `IngredientDetailsPanel`: Macro editing (protein/carbs/fat/fiber) + "save as my food" checkbox. Already integrated into IngredientEditor.
- `useFoodsSearch` hook: Autocomplete search already connected to backend `/api/foods/search`.
- `usePatchNutritionLog` mutation: Existing hook for updating nutrition logs — may need extension for ingredients array.

### Established Patterns
- `DayMealsList` uses local state (`editingId`) to track which meal is in edit mode — one at a time.
- Forms use controlled state with explicit "Save"/"Cancel" buttons (see `MealEditForm` lines 305-397).
- React Query invalidation on successful mutation re-fetches the meal list.
- Frontend API types in `types/api.ts`; backend response schemas in `domains/nutrition/schemas.py`.

### Integration Points
- `MealRow` component (DayMealsList.tsx:205) — replace `MealEditForm` render with `IngredientEditor`
- `usePatchNutritionLog` mutation — extend payload to include ingredients array
- Backend `PATCH /api/nutrition/{id}` — extend to accept and persist ingredients
- `NutritionLogWithIngredients` type already includes `ingredients: MealIngredient[]`

</code_context>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches. The existing `IngredientEditor` component is the reference implementation; this phase wires it into the confirmed-meal editing flow.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 1-Ingredient Editor UI*
*Context gathered: 2026-05-19*
