# Roadmap: Transparent Calorie Computation Editor

**Created:** 2026-05-19
**Phases:** 4
**Granularity:** Coarse

## Phase Overview

| # | Phase | Goal | Requirements |
|---|-------|------|--------------|
| 1 | Ingredient Editor UI | Replace flat MealEditForm with ingredient-level editor showing all editable fields | EDIT-01..08 |
| 2 | Unit Conversions & Food Library | Add unit_conversions table, wire "save for future" to persist both kcal/100g and unit→gram mappings | FOOD-01..04 |
| 3 | AI Extraction Integration | Extraction engine consults user's saved conversions and food library before LLM guess | AIEX-01..02 |
| 4 | Portion Math | Editor visibility of portion fields end-to-end on `/fitness` page | SPEC-1..7 |

---

### Phase 1: Ingredient Editor UI
**Goal:** When a user taps Edit on a confirmed meal, they see all ingredients with editable qty/unit/grams/kcal/macros fields, and total kcal recomputes from the sum.
**Success Criteria:**
1. Clicking Edit on a confirmed meal shows IngredientEditor with all existing ingredients
2. User can edit qty, unit, grams_equivalent, kcal, protein_g, carbs_g, fat_g, fiber_g per ingredient
3. Editing ingredient kcal values causes total_kcal to recompute as sum of ingredient kcals
4. User can add new ingredients and remove existing ones
5. Food name autocomplete dropdown works when typing ingredient names

**Requirements:** EDIT-01, EDIT-02, EDIT-03, EDIT-04, EDIT-05, EDIT-06, EDIT-07, EDIT-08
**Plans:** 2 plans

Plans:
- [x] 01-01-PLAN.md — Extend frontend API types and create usePatchMeal mutation hook
- [x] 01-02-PLAN.md — Replace MealEditForm with IngredientEditor in DayMealsList

---

### Phase 2: Unit Conversions & Food Library
**Goal:** When user checks "Save for future", both calorie density (kcal/100g) and unit-to-gram conversions (e.g., 1 spray = 0.5g) are persisted to their food library and applied to subsequent meal edits.
**Success Criteria:**
1. New `unit_conversions` table stores user-defined unit→gram mappings per food
2. "Save for future" checkbox persists kcal/100g + macros to FoodItem (existing behavior extended)
3. "Save for future" also persists unit→gram conversion when user edits grams_equivalent
4. System extrapolates per-unit values from bulk edit (10 sprays = 5g → 1 spray = 0.5g)
5. Backend API supports CRUD for unit conversions

**Requirements:** FOOD-01, FOOD-02, FOOD-03, FOOD-04
**Plans:** 2 plans

Plans:
- [x] 02-01-PLAN.md — Create UnitConversion model, migration, CRUD service, and REST API endpoints
- [x] 02-02-PLAN.md — Wire frontend "Save for future" to persist unit conversions alongside food corrections

---

### Phase 3: AI Extraction Integration
**Goal:** When the AI extraction engine encounters an ingredient, it looks up the user's saved unit conversions and food library values before falling back to LLM estimation.
**Success Criteria:**
1. Extraction engine queries unit_conversions table for matching food+unit before LLM guess
2. Extraction engine uses user's FoodItem kcal_per_100g when a match exists
3. Ingredient confidence is "high" when using user-saved values vs "low" for LLM guesses

**Requirements:** AIEX-01, AIEX-02
**Plans:** 1 plan

Plans:
- [x] 03-01-PLAN.md — Wire user unit conversions and food library into AI extraction pipeline

---

### Phase 4: Portion Math
**Goal:** When a user logs "made X with these ingredients, had Y grams of it", the pipeline persists `prepared_total_g` and `consumed_g` on the meal log and computes total kcal/macros as `(sum of ingredient kcals) × consumed_g / prepared_total_g`, with both numbers visible and editable in the calorie editor.
**Success Criteria:**
1. `nutrition_logs` carries nullable `prepared_total_g` and `consumed_g` columns; legacy rows render correctly with both NULL
2. Cardinal input *"made salad with 200g paneer, 200g sweet corn, 100g broccoli, 6 sprays oil. Had 250g of this salad"* → `total_kcal` within ±10% of ~363 kcal (rejects the previous-bug ~726)
3. Editor exposes `Prepared (g)` and `You ate (g)` editable fields behind a `✐ split portion` affordance; setting `consumed_g` to equal `prepared_total_g` doubles total kcal from the 250g portion display
4. PATCH `/fitness/meals/{id}` accepts `prepared_total_g` and `consumed_g`, server-scales ingredient rows on persist
5. Fail-loud preserved: when `prepared_total_g <= 0` and `consumed_g` is set, `total_kcal` becomes None (no silent divide-by-zero)

**Requirements:** SPEC-1, SPEC-2, SPEC-3, SPEC-4, SPEC-5, SPEC-6, SPEC-7 (phase-internal; see `.planning/phases/04-portion-math/04-SPEC.md`)
**Plans:** 5 plans (4 complete, 1 in progress — gap closure)

**Wave 1 *(no dependencies)***
- [x] 04-01-PLAN.md — Schema migration + Pydantic types (`prepared_total_g`, `consumed_g`, `consumed_fraction`)

**Wave 2 *(blocked on Wave 1 completion)***
- [x] 04-02-PLAN.md — Extraction prompt + enrichment scaling

**Wave 3 *(blocked on Waves 1–2)***
- [x] 04-03-PLAN.md — Service layer + PATCH endpoint wiring (server-side rescale on portion-only PATCH)

**Wave 4 *(blocked on Waves 1, 3)***
- [x] 04-04-PLAN.md — Editor portion row UI (recipe-view body contract)

**Wave 5 *(gap closure — blocked on Wave 4)***
- [ ] 04-05-PLAN.md — Wire `/fitness` meal list to `GET /fitness/meals` (closes Gap 1 from `04-HUMAN-UAT.md`)

**Cross-cutting constraints:**
- Wire contract: storage holds SCALED ingredient kcal/macros; PATCH bodies carry RECIPE-VIEW values; server scales on persist by `consumed_g / prepared_total_g`
- Phase 1 invariant preserved: `total_kcal = sum(MealIngredient.kcal)` after persistence
- Legacy rows (NULL portion fields) must NOT be backfilled when the user saves unrelated edits

---

## Dependencies

```
Phase 1 (UI) ──────────────────────► standalone
Phase 2 (Persistence) ─────────────► standalone (backend)
Phase 3 (AI Integration) ──────────► depends on Phase 2 (needs unit_conversions table)
Phase 4 (Portion Math) ────────────► standalone (extends Phase 1's editor + Phase 3's enrichment)
```

Phase 1 and Phase 2 can run in parallel. Phase 3 depends on Phase 2. Phase 4 builds on Phases 1 + 3.

---
*Roadmap created: 2026-05-19*
*Last updated: 2026-05-20 after Phase 4 gap closure planning (Plan 04-05)*
