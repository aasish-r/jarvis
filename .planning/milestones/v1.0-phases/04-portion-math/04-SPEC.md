# Phase 4: Portion Math — Specification

**Created:** 2026-05-20
**Ambiguity score:** 0.10
**Requirements:** 7 locked

## Goal

When a user logs "made X with these ingredients, had Y grams of it", the pipeline persists `prepared_total_g` and `consumed_g` on the meal log and computes total kcal/macros as `(sum of ingredient kcals) × consumed_g / prepared_total_g`, with both numbers visible and editable in the calorie editor.

## Background

The `Transparent Calorie Computation Editor` milestone (phases 1–3) shipped a per-ingredient editor that exposes qty/unit/grams/kcal/macros for each meal ingredient. `enrich_meal_extractions()` (`backend/app/ai/enrich.py:139–148`) sums every ingredient's kcal directly into `nutrition_log.total_kcal`. Frontend `IngredientEditor` does the same on the read path.

**Current bug observed in prod (2026-05-20):** input *"I made salad with 200g paneer, 200g sweet corn, 100g broccoli and 6 sprays oil. Had 250g of this salad for dinner"* logs ~726 kcal because the pipeline treats the prepared composition as the consumed meal. The actual consumed value is ~363 kcal (250g of a ~506g bowl).

**Schema gap:** `nutrition_logs` has no field for the prepared total. The data model conflates *what was prepared* with *what was consumed*. There is also no signal to the LLM extractor that "had 250g of this" is a portion fraction over the prior ingredient list.

**Out-of-phase decision:** explicit saved-meals registry and "leftover/yesterday's X" reference resolution are deliberately deferred to a follow-on phase. This phase covers the freshly-prepared portion case only.

## Requirements

1. **Schema columns**: `nutrition_logs` carries `prepared_total_g` and `consumed_g` as nullable floats.
   - Current: `nutrition_logs` has `total_kcal`, `total_protein_g`, etc.; no portion columns.
   - Target: Migration adds `prepared_total_g: float | null` and `consumed_g: float | null`. Rows pre-dating this phase keep both NULL (no backfill).
   - Acceptance: `alembic upgrade head` succeeds on a DB that contains pre-phase rows; `SELECT prepared_total_g, consumed_g FROM nutrition_logs LIMIT 1` returns NULL for legacy rows; new inserts can populate either or both.

2. **Extraction schema**: `ExtractedNutrition` (Pydantic) carries `prepared_total_g` and `consumed_g`.
   - Current: `ExtractedNutrition` (`backend/app/ai/schemas.py:37`) has `ingredients[]`, `meal_type`, `meal_name`, etc. — no portion fields.
   - Target: Two new optional float fields `prepared_total_g` and `consumed_g`. When both null, behavior is identical to today.
   - Acceptance: Pydantic round-trip validation passes for `{prepared_total_g: 506, consumed_g: 250}`; absent both fields, the model still validates and the meal logs at full strength.

3. **LLM portion recognition**: The meal extraction prompt teaches the model to recognize "made X, had Y grams/portion of it" patterns and emit the prepared composition as `ingredients[]` AND the consumed portion as `consumed_g`, with `prepared_total_g` left null (the enrichment step computes it).
   - Current: Prompt (`backend/app/ai/prompts.py:127–146`) has no portion grammar. The model treats "had 250g of this salad" as either a single ingredient or by silently scaling ingredient qtys.
   - Target: Prompt explicitly handles "had Y g/portion/bowl/half of it/the X I made" forms, with examples covering grams, fractions, and named portions; populates `consumed_g` when stated. Does NOT modify the `ingredients[]` qtys — they remain the prepared composition.
   - Acceptance: For the prod-failure input, the extracted JSON contains 4 ingredients at original qtys (200g paneer, 200g corn, 100g broccoli, 6 sprays oil) AND `consumed_g=250`.

4. **Enrichment computes prepared_total and applies portion ratio**: `enrich_meal_extractions()` populates `prepared_total_g = sum(ingredient.grams_equivalent)` and, when `consumed_g` is present, scales every ingredient's `kcal`/`protein_g`/`carbs_g`/`fat_g`/`fiber_g` by `consumed_g / prepared_total_g` before totals are summed.
   - Current: `enrich.py:124–148` writes raw ingredient kcal/macros and sums them into `total_kcal`. No portion logic.
   - Target: After resolving each ingredient, set `prepared_total_g` on `parsed_data`; if `consumed_g` is set and `prepared_total_g > 0`, scale every per-ingredient kcal/macro before the sum, and store both `prepared_total_g` and `consumed_g` on `parsed_data`. When `consumed_g` is null, behavior matches today (no scaling).
   - Acceptance: Unit test asserts that for 4 ingredients summing to 506g and `consumed_g=250`, `total_kcal` equals `(unscaled_sum × 250 / 506)` ± 0.5 kcal.

5. **Persisted ingredients reflect consumed values**: `MealIngredient` rows persist the SCALED kcal/macros (the consumed amount), and `NutritionLog` persists `prepared_total_g` and `consumed_g`.
   - Current: `confirm_meal_with_ingredients()` (`backend/app/domains/nutrition/service.py:99`) writes ingredient rows verbatim from `parsed_data.ingredients[]`.
   - Target: Service writes `prepared_total_g` and `consumed_g` to the log, and writes ingredient rows with kcal/macros already scaled (so reads do not need to re-apply the ratio). `grams_equivalent` on each ingredient row remains the PREPARED grams (so the editor can show "200g paneer" in the recipe view).
   - Acceptance: Hand-craft a parsed_data with the prod-failure shape, run `confirm_meal_with_ingredients`, then read back: `log.prepared_total_g == 506`, `log.consumed_g == 250`, `sum(ingredient.kcal)` equals scaled total within ±0.5 kcal, individual `ingredient.grams_equivalent` values match the prepared (unscaled) grams.

6. **Calorie editor shows + edits both numbers**: `IngredientEditor` displays `prepared_total_g` and `consumed_g` as a portion row; editing either recomputes the displayed totals client-side and `total_kcal` is `sum(scaled ingredient kcals)`. The PATCH payload includes both fields.
   - Current: `IngredientEditor` shows `total_kcal` as `sum(ingredient.kcal)`. No portion row.
   - Target: Two editable numeric inputs labeled `Prepared (g)` and `You ate (g)`. When `prepared_total_g` is null (legacy rows), show the row with `prepared_total_g` defaulting to `sum(grams_equivalent)` and `consumed_g` defaulting to the same value (i.e., 100% portion) — saving persists those values. Editing `consumed_g` re-renders ingredient kcal/macro displays as `value × consumed_g / prepared_total_g`.
   - Acceptance: Open a meal with `prepared_total_g=506`, `consumed_g=250` in the editor; change `consumed_g` to 506 and verify total kcal doubles in the displayed sum. PATCH request body includes both fields.

7. **PATCH endpoint accepts portion fields**: The meal-update API accepts `prepared_total_g` and `consumed_g`, persists them, and recomputes ingredient kcal/macros and totals server-side.
   - Current: `update_meal_ingredients()` (`backend/app/domains/nutrition/service.py:200`) only takes `new_ingredients`. There's no portion field on the route.
   - Target: PATCH `/api/nutrition/logs/{id}` accepts optional `prepared_total_g` and `consumed_g`. When provided, the service rewrites ingredient rows' kcal/macros to the scaled values and updates `_recompute_totals` to use the scaled rows. `grams_equivalent` on each ingredient stays unchanged (prepared grams).
   - Acceptance: A PATCH with `consumed_g=506` (full portion) on a meal previously stored at `consumed_g=250` doubles `total_kcal` and updates each `ingredient.kcal` to its unscaled value. A subsequent GET returns the new totals.

## Boundaries

**In scope:**
- New columns `prepared_total_g` and `consumed_g` on `nutrition_logs`
- Pydantic schema additions on `ExtractedNutrition`
- Prompt update teaching the LLM to extract portion phrases as `consumed_g`
- Enrichment pipeline computes `prepared_total_g` and applies the consumed/prepared ratio before persisting ingredient and total kcal/macros
- Confirm + PATCH service paths handle the two new fields
- `IngredientEditor` UI exposes `Prepared (g)` and `You ate (g)` as editable fields
- Falsifiable end-to-end test: the prod-failure input results in `total_kcal` within ±10% of hand-computed truth (~363 kcal)

**Out of scope:**
- Saved-meals registry (explicit save / library / "save as named dish" checkbox) — a separate phase will spec this
- Reference resolution for "yesterday's X" / "leftover X" / "the salad I made yesterday" — depends on the registry; deferred
- Editing/deleting saved meals (library management UI) — depends on registry
- AI auto-suggestions to "save this dish" after repeated combos — explicit-only is the v1 ergonomic
- Backfilling old `nutrition_logs` rows with portion data — new columns are nullable; legacy rows display via the legacy default (100% portion)
- Mid-meal updates via journal grammar ("actually had 300g, not 250") — user edits via the calorie editor for now
- Multi-portion / split logging ("ate 250g for lunch and 200g for dinner from the same bowl") — single meal log per input

## Constraints

- Must work within the existing extraction pipeline (`triage → MealExtractor → enrich_meal_extractions`) — no new orchestration layer.
- New columns must be nullable to avoid a destructive migration on existing data; legacy rows must read correctly without a backfill.
- LLM calls must continue to route through `app/ai/llm.py` (no direct `litellm` import).
- All DB queries must remain user-scoped (`user_id` filter on every select).
- Per-ingredient `grams_equivalent` stays as PREPARED grams (consistent with the recipe view); kcal/macros on stored ingredient rows reflect the CONSUMED amount.
- Phase 1's `IngredientEditor` API contract: `total_kcal = sum(ingredient.kcal)` must continue to hold post-phase. (We achieve this by storing scaled per-ingredient kcal.)
- "Fail loud in kcal computation" memory applies: if `prepared_total_g <= 0` and `consumed_g` is set, surface the issue (set total to None and add a `resolution_issue`) rather than silently dividing by zero or substituting a default.

## Acceptance Criteria

- [ ] `alembic upgrade head` adds `prepared_total_g` and `consumed_g` columns to `nutrition_logs`; existing rows render correctly (NULL on both columns is treated as 100% portion in read paths).
- [ ] Extracting *"I made salad with 200g paneer, 200g sweet corn, 100g broccoli and 6 sprays oil. Had 250g of this salad for dinner"* yields `consumed_g=250`, four `ingredients[]` entries at original prepared qtys, and (after enrichment) `prepared_total_g≈506`.
- [ ] After persistence, `nutrition_logs.total_kcal` for that input is within ±10% of the hand-computed truth (~363 kcal); the previous-behavior figure (~726 kcal) is rejected.
- [ ] `IngredientEditor` renders `Prepared (g)` and `You ate (g)` as editable fields; setting `consumed_g` to equal `prepared_total_g` causes total kcal to double from the 250g portion display.
- [ ] PATCH `/api/nutrition/logs/{id}` with `consumed_g` updated rewrites every ingredient row's kcal/macros to the scaled value AND updates `nutrition_log.total_kcal` to match `sum(ingredient.kcal)`.
- [ ] Legacy meal logs (created before this phase) open in the editor with `prepared_total_g` defaulting to `sum(grams_equivalent)` and `consumed_g` defaulting to the same — i.e., they read as 100% portion and continue to compute correctly.
- [ ] No-portion-input meals (e.g. *"had 200g paneer for lunch"*) extract with `consumed_g=null` and behave identically to today (no scaling, full kcal).
- [ ] Unit test in `backend/tests/` asserts the scaling formula is applied correctly given a synthetic `parsed_data` (no LLM in the loop).
- [ ] When `prepared_total_g <= 0` and `consumed_g` is set, the enrichment surfaces a `resolution_issue` and `total_kcal=None` (per the fail-loud memory).

## Ambiguity Report

| Dimension          | Score | Min  | Status | Notes                                                       |
|--------------------|-------|------|--------|-------------------------------------------------------------|
| Goal Clarity       | 0.95  | 0.75 | ✓      | Single sentence target with formula and editor visibility   |
| Boundary Clarity   | 0.92  | 0.70 | ✓      | Saved-meals registry & recall explicitly deferred           |
| Constraint Clarity | 0.85  | 0.65 | ✓      | Schema, pipeline, fail-loud, user-scoping locked            |
| Acceptance Criteria| 0.85  | 0.70 | ✓      | 9 falsifiable checkboxes incl. ±10% prod-input verification |
| **Ambiguity**      | 0.10  | ≤0.20| ✓      |                                                             |

## Interview Log

| Round | Perspective       | Question summary                                       | Decision locked                                                                                              |
|-------|-------------------|--------------------------------------------------------|--------------------------------------------------------------------------------------------------------------|
| 1     | Researcher        | Save trigger / recall grammar / portion-math coupling  | Save = checkbox; recall via LLM over recent (today/yesterday) or saved registry; portion math is independent |
| 2     | Simplifier        | Portion data shape / match confidence / save granularity | Two grams (prepared+consumed); auto-log only at high confidence else bell; saved meal = food-like + ingredients visible |
| 3     | Boundary Keeper   | What's out, MVP slice, cardinal check                  | Defer library mgmt UI / auto-suggest / backfill / mid-meal updates. MVP = portion math first; saved meals later. Cardinal = end-to-end input → correct kcal |
| 4     | Failure Analyst   | Recall in this phase? / ambiguous yesterday match / worst silent failure | Recall ships entirely in NEXT phase; literal "yesterday" date filter for that phase. This phase's worst silent failures: wrong portion base + wrong recall match |

---

*Phase: 04-portion-math*
*Spec created: 2026-05-20*
*Next step: /gsd:discuss-phase 4 — implementation decisions (prompt wording, scaling order, UI layout, migration details)*
