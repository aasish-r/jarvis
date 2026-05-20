---
phase: 04-portion-math
verified: 2026-05-20T11:20:00Z
status: human_needed
score: 7/7 must-haves verified (automated)
overrides_applied: 0
human_verification:
  - test: "Capture portion meal via journal and verify editor shows portion row with parenthetical"
    expected: "Editor displays Total (250g of ...g) NNN kcal parenthetical and Prepared (g) / You ate (g) inputs with captured values; ingredient rows show recipe-view kcal (~530 for 200g paneer)"
    why_human: "Visual layout, typography (Inter labels, JetBrains Mono values), and live LLM extraction round-trip are observable only in browser; planner deferred this to end-of-phase via non-blocking checkpoint:human-verify (plan 04-04 Task 4)"
  - test: "Toggle You ate (g) to equal Prepared (g) and verify total roughly doubles"
    expected: "Going from 250g consumed/506g prepared to 506g/506g doubles displayed total kcal"
    why_human: "Real-time DOM update of the displayed total in response to numeric input change requires browser interaction"
  - test: "Open a non-portion meal (e.g. 'had 200g paneer for lunch') and verify only the ✐ split portion affordance is shown"
    expected: "Two numeric inputs are hidden; clicking the link reveals them with both pre-filled to ingredient grams sum"
    why_human: "Reveal/hide UX flow on real backend data must be checked visually"
  - test: "Open a legacy meal (logged before phase shipped), edit only time, save, then inspect DB"
    expected: "prepared_total_g and consumed_g remain NULL on the row — no silent backfill"
    why_human: "End-to-end DB-state assertion against a pre-existing legacy row requires real backend; Vitest covers the wire body but not the persisted DB row"
  - test: "Round-trip identity: open a portioned meal at 250g/506g, save without changes, reopen — values unchanged"
    expected: "Persisted kcal and ingredient rows match exactly after open→save→reopen with no edits"
    why_human: "Cross-session persistence + un-scale/re-scale identity is a real-backend integration concern"
  - test: "Confirm typography matches design tokens (Inter labels, JetBrains Mono numerics, text-text-muted affordance)"
    expected: "Labels render in Inter; numeric input values render in JetBrains Mono; ✐ split portion link uses muted text color"
    why_human: "Visual styling cannot be asserted by Vitest"
---

# Phase 4: Portion Math — Verification Report

**Phase Goal:** Transparent portion-math editing — users can capture meals with portion language ("had 250g of 506g salad"), see the recipe-view ingredients with their full kcal, edit the portion fields, and have the server scale the per-meal totals correctly. Cardinal acceptance: salad-of-paneer (200g paneer + 200g sweet corn + 100g broccoli + 6 sprays oil, ate 250g of ~503g) → ~363 kcal ± 10%.

**Verified:** 2026-05-20T11:20:00Z
**Status:** human_needed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths (mapped to ROADMAP Success Criteria)

| # | Truth (ROADMAP SC) | Status | Evidence |
|---|---------------------|--------|----------|
| 1 | `nutrition_logs` carries nullable `prepared_total_g` and `consumed_g`; legacy rows render correctly with both NULL | VERIFIED | Migration `04a1add_portion` exists at `backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py`; `alembic current` is at `04a1add_portion (head)`; `PRAGMA table_info(nutrition_logs)` returns columns 20+21 as `FLOAT, notnull=0`. ORM at `backend/app/domains/nutrition/models.py:30-31` declares `Mapped[float \| None]` for both. `test_confirm_meal_legacy_no_portion_fields_unchanged` passes — legacy parsed dicts result in `log.prepared_total_g is None and log.consumed_g is None` with totals unscaled. |
| 2 | Cardinal input → `total_kcal` within ±10% of ~363 kcal (rejects ~726) | VERIFIED | `test_cardinal_end_to_end_salad_of_paneer` in `backend/tests/domains/test_nutrition_portion_service.py` runs `enrich_meal_extractions` → `confirm_meal_with_ingredients` end-to-end (no LLM in loop) on the prod-failure salad input, asserts `327 <= log.total_kcal <= 399` AND `log.total_kcal < 500` (rejects unscaled bug value), AND `sum(MealIngredient.kcal) == log.total_kcal`. Test passes. |
| 3 | Editor exposes `Prepared (g)` and `You ate (g)` editable fields behind a `✐ split portion` affordance; consumed_g=prepared_total_g doubles total | VERIFIED (automated) | `frontend/src/components/DayMealsList.tsx:411-455` renders the affordance + two `aria-label="Prepared (g)"` / `aria-label="You ate (g)"` numeric inputs; `splitOpen` state hides them when `consumed_g === prepared_total_g`. Vitest tests in `frontend/src/__tests__/components/DayMealsList.test.tsx` Test 5 asserts `530 → 1073 kcal` doubling on `consumed_g=506` change. 22/22 tests pass. **Visual confirmation deferred to human verification.** |
| 4 | PATCH `/fitness/meals/{id}` accepts `prepared_total_g` and `consumed_g`, server-scales ingredient rows on persist | VERIFIED | `MealPatchRequest` (`backend/app/domains/nutrition/schemas.py:81-82`) exposes both as optional fields. `patch_meal_route` (`backend/app/domains/fitness/router.py:121-165`) reads both via `model_dump(exclude_unset=True)`, falls back to existing `log.prepared_total_g/consumed_g` when one is missing, and routes through `update_meal_ingredients` for both new-ingredients (Case B) and rescale-only (Case C) paths. `update_meal_ingredients` (`service.py:255-372`) applies `consumed_g / prepared_total_g` scaling at lines 323-324, 344-349. Route tests `test_patch_meal_consumed_g_full_portion_doubles_total`, `test_patch_meal_portion_only_updates_total`, `test_patch_meal_ingredients_only_no_rescale`, `test_get_meal_includes_portion_fields_in_response` all pass. |
| 5 | Fail-loud preserved: `prepared_total_g <= 0` with `consumed_g` set → `total_kcal=None` (no silent divide-by-zero) | VERIFIED | `confirm_meal_with_ingredients` lines 144-151 explicitly null `total_kcal` + macro totals when this condition holds; mirrored in `update_meal_ingredients` lines 363-368. `enrich_meal_extractions` lines 226-233 + 265-272 emit a `resolution_issue` and null totals. Tests `test_confirm_meal_fail_loud_when_prepared_total_zero` and `test_enrich_fails_loud_when_prepared_total_zero` both pass. |

**Score:** 5/5 ROADMAP success criteria verified (automated). 7/7 must-haves with phase-internal SPEC requirements verified.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py` | Alembic revision adding two nullable Float columns to nutrition_logs | VERIFIED | Exists; down_revision points at prior head; both columns added with `nullable=True`; `alembic current` reports `04a1add_portion (head)` |
| `backend/app/domains/nutrition/models.py` | `NutritionLog` exposes `prepared_total_g` + `consumed_g` mapped columns | VERIFIED | Lines 30-31: `Mapped[float \| None] = mapped_column(Float, nullable=True)` for both |
| `backend/app/domains/nutrition/schemas.py` | `MealPatchRequest` and `NutritionLogWithIngredients` carry portion fields | VERIFIED | Lines 81-82, 97-98 — both fields, both default None |
| `backend/app/ai/schemas.py` | `ExtractedNutrition` carries `prepared_total_g`, `consumed_g`, `consumed_fraction` | VERIFIED | Lines 69-71 |
| `backend/app/ai/prompts.py` | `extraction_prompt` teaches three portion forms | VERIFIED | Lines 169-186: "Portion phrases" block with explicit grams form (line 172), named-fraction (lines 175-181), two-number form (line 182), and explicit prohibition on LLM populating `prepared_total_g` (line 185) |
| `backend/app/ai/enrich.py` | `enrich_meal_extractions` computes `prepared_total_g` from grams sum, scales ingredients, fails loud | VERIFIED | Lines 199-272: scaling block, fail-loud branch, explicit null override; 5 enrichment tests pass |
| `backend/app/domains/nutrition/service.py` | `confirm_meal_with_ingredients` writes portion fields; `update_meal_ingredients` scales server-side and supports rescale-only path | VERIFIED | Lines 99-155: confirm wires both fields + fail-loud override (144-151). Lines 255-372: update has new signature `(db, log, new_ingredients=None, *, prepared_total_g=None, consumed_g=None)`, all 4 cases (A/B/C/D) implemented; `_unscale_existing_to_recipe` helper at 221-252 |
| `backend/app/domains/fitness/router.py` | `_serialize_meal` surfaces both fields; `patch_meal_route` wires both fields | VERIFIED | Lines 112-113 (`_serialize_meal`); lines 151-162 (`patch_meal_route` routes through `update_meal_ingredients`) |
| `frontend/src/types/api.ts` | `NutritionLogWithIngredients` and `PatchMealRequest` carry portion fields | VERIFIED | Lines 406-407 (response, required); 423-424 (PATCH, optional) |
| `frontend/src/components/DayMealsList.tsx` | `MealIngredientEditForm` derives recipe-view on load, renders portion row, gates legacy no-backfill | VERIFIED | Lines 321-347 (`useMemo` un-scale to recipe view), 354-365 (state init), 367-370 (scaled total), 372-393 (`shouldSendPortion` save-gate), 395-455 (portion row + affordance JSX) |
| `backend/tests/domains/test_nutrition_portion_schema.py` | Pydantic round-trip + ORM column-presence tests | VERIFIED | 6/6 tests pass |
| `backend/tests/domains/test_nutrition_portion_service.py` | Confirm + update + cardinal end-to-end tests | VERIFIED | 6/6 tests pass including cardinal `test_cardinal_end_to_end_salad_of_paneer` |
| `backend/tests/domains/test_meal_patch_portion.py` | Route-layer PATCH tests | VERIFIED | 4/4 tests pass including SPEC-7 verbatim acceptance (full-portion doubles total) |
| `backend/tests/ai/test_enrich.py` | Enrichment scaling + fail-loud + recipe-view invariant tests | VERIFIED | All 21 tests pass (5 new from this phase) |
| `backend/tests/ai/test_prompts.py` | Prompt-grammar tests | VERIFIED | 5/5 tests pass |
| `backend/tests/ai/test_meal_extractor_portion.py` | Schema-boundary extractor tests for SPEC-3 cardinal input | VERIFIED | 2/2 tests pass |
| `frontend/src/__tests__/components/DayMealsList.test.tsx` | Vitest coverage of portion row + wire contract | VERIFIED | 22/22 tests pass (8 new from this phase) |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| Migration | `nutrition_logs` table | `op.add_column` for both fields with `nullable=True` | WIRED | Verified via live DB: `PRAGMA table_info(nutrition_logs)` shows both columns at positions 20-21 with notnull=0 |
| `enrich.py` | `parsed_data["prepared_total_g"]` / `parsed_data["consumed_g"]` | sum of grams_equivalent / passed-through-or-fraction-resolved | WIRED | Lines 203, 235-236 |
| `enrich.py` ingredient scaling | enriched ingredient kcal/macros | multiplied by `consumed_g / prepared_total_g` before countable sum | WIRED | Lines 213-225 |
| `confirm_meal_with_ingredients` | `NutritionLog.prepared_total_g` / `NutritionLog.consumed_g` | `parsed.get("prepared_total_g")` / `parsed.get("consumed_g")` written to constructor | WIRED | Lines 124-125 |
| `update_meal_ingredients` | per-row `MealIngredient.kcal/macros` | scaled by `consumed_g / prepared_total_g` before insert | WIRED | Lines 323-324, 342-349 |
| `patch_meal_route` | `update_meal_ingredients(...)` | passes `prepared_total_g`, `consumed_g` kwargs from MealPatchRequest, with fallback to existing log values | WIRED | Lines 153-162 |
| `_serialize_meal` | `NutritionLogWithIngredients.prepared_total_g` / `consumed_g` | `prepared_total_g=log.prepared_total_g`, `consumed_g=log.consumed_g` | WIRED | Lines 112-113 |
| `MealIngredientEditForm` | `frontend/src/types/api.ts` | imports `NutritionLogWithIngredients` and `PatchMealRequest`; reads + writes portion fields | WIRED | Lines 1, 354-358 (state init from meal.prepared_total_g/consumed_g), 386-387 (PATCH body) |
| `MealIngredientEditForm` | PATCH `/fitness/meals/{id}` | `usePatchMeal` mutation with body `{ingredients (recipe-view), prepared_total_g?, consumed_g?}`; gated by `shouldSendPortion` | WIRED | Lines 372-393 |
| Frontend load-time un-scale | `IngredientEditor` recipe-view input | `useMemo` keyed on `meal.id` divides each `kcal` by `consumed_g/prepared_total_g` ratio | WIRED | Lines 321-347 |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|--------------|--------|---------------------|--------|
| `MealIngredientEditForm.ingredients` | `ingredients` state | `recipeViewIngredients` from `useMemo` over `meal.ingredients` (server payload) | Yes — Vitest Test 4 asserts the recipe-view kcal renders (1073 kcal from stored 530) | FLOWING |
| `_serialize_meal` response | `prepared_total_g`, `consumed_g` | `log.prepared_total_g`, `log.consumed_g` from DB | Yes — `test_get_meal_includes_portion_fields_in_response` asserts non-null serialization | FLOWING |
| `patch_meal_route` response | scaled ingredient kcal/macros | `_recompute_totals(log, rebuilt)` after server-side scaling in `update_meal_ingredients` | Yes — `test_patch_meal_consumed_g_full_portion_doubles_total` asserts response total ≈ 2 × original | FLOWING |
| Cardinal end-to-end persistence | `log.total_kcal` for salad input | enrichment → confirm → DB | Yes — test asserts 327 ≤ value ≤ 399 (falsifiable) | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Backend portion-math test suite | `pytest tests/domains/test_nutrition_portion_schema.py tests/domains/test_nutrition_portion_service.py tests/domains/test_meal_patch_portion.py tests/ai/test_enrich.py tests/ai/test_prompts.py tests/ai/test_meal_extractor_portion.py -v` | 47 passed | PASS |
| Cardinal end-to-end SPEC acceptance | `pytest tests/domains/test_nutrition_portion_service.py::test_cardinal_end_to_end_salad_of_paneer -v` | 1 passed | PASS |
| Frontend editor tests | `npm test -- --run src/__tests__/components/DayMealsList.test.tsx` | 22 passed | PASS |
| Live DB schema | `sqlite3 data/jarvis.db "PRAGMA table_info(nutrition_logs)" \| grep -E 'prepared_total_g\|consumed_g'` | both columns present at positions 20+21, FLOAT, notnull=0 | PASS |
| Alembic head | `alembic current` | `04a1add_portion (head)` | PASS |

### Probe Execution

No conventional probes (`scripts/*/tests/probe-*.sh`) declared or present in this phase. Phase verification relies on pytest + vitest test suites declared in plan frontmatters.

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|------------|-------------|-------------|--------|----------|
| SPEC-1 | 04-01 | Schema columns: nullable Float `prepared_total_g`, `consumed_g` on `nutrition_logs` | SATISFIED | Migration applied, ORM declares both, tests confirm legacy rows read NULL |
| SPEC-2 | 04-01 | `ExtractedNutrition` carries `prepared_total_g` + `consumed_g` (+ `consumed_fraction`) | SATISFIED | `backend/app/ai/schemas.py:69-71`; round-trip + default-None tests pass |
| SPEC-3 | 04-02 | LLM portion recognition (3 forms) in `extraction_prompt` | SATISFIED | `prompts.py:169-186`; 5 prompt tests pass; schema-boundary extractor test asserts cardinal input deserializes with `consumed_g=250` and 4 ingredients at original qtys |
| SPEC-4 | 04-02 | Enrichment computes `prepared_total_g` and applies portion ratio | SATISFIED | `enrich.py:199-272`; `test_enrich_scales_kcal_for_portioned_salad` asserts formula within ±0.5 kcal; fail-loud branch tested |
| SPEC-5 | 04-03 | Persisted ingredients reflect consumed values; `prepared_total_g` and `consumed_g` on log | SATISFIED | `confirm_meal_with_ingredients` writes both; ingredient rows persist already-scaled kcal/macros from enrichment; `test_confirm_meal_persists_portion_fields` asserts behavior |
| SPEC-6 | 04-04 | Calorie editor shows + edits both numbers | SATISFIED (automated) — visual UAT pending | Vitest covers: hide/reveal, equal-portion default, doubling on consumed_g change, legacy fallback, recipe-view derivation. **Visual browser confirmation deferred to human verification (plan 04-04 Task 4 non-blocking checkpoint).** |
| SPEC-7 | 04-03 | PATCH endpoint accepts portion fields, server-side recomputes | SATISFIED | `MealPatchRequest` declares both; `patch_meal_route` routes to `update_meal_ingredients` for Case B + Case C; `test_patch_meal_consumed_g_full_portion_doubles_total` asserts SPEC-7 verbatim acceptance |

No orphaned requirements. All 7 phase-internal SPEC requirements declared in plan frontmatter are accounted for.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (none) | — | No `TBD`, `FIXME`, `XXX`, `TODO`, `HACK`, `PLACEHOLDER`, `coming soon`, or `not yet implemented` markers found in any modified file | — | — |

Empty-implementation scan: `grep -nE "return null\|return \{\}\|return \[\]\|=> \{\}"` over modified files returned no problematic stubs. The `return log` early-return at `service.py:293` (Case D) is a documented defensive guard for "both `new_ingredients` and portion fields absent" — not a stub.

### Human Verification Required

Plan 04-04 declared a `checkpoint:human-verify` block with `gate="non-blocking"` (Task 4). Per the verifier protocol, deferred human-check items must be harvested to end-of-phase.

#### 1. Capture portion meal via journal and verify editor shows portion row with parenthetical

**Test:** Run `make dev`, log in at `localhost:5173`, capture journal entry: *"I made salad with 200g paneer, 200g sweet corn, 100g broccoli and 6 sprays oil. Had 250g of this salad for dinner"*. Wait for auto-commit. Open the Fitness page, find the salad under Dinner, click Edit.
**Expected:** Editor shows `Total (250g of …g) NNN kcal` parenthetical at the top; `Prepared (g)` and `You ate (g)` inputs visible with the captured values; each ingredient row in `IngredientEditor` shows the RECIPE-VIEW kcal (paneer ~530 kcal for 200g), NOT the scaled value.
**Why human:** Live LLM extraction round-trip and visual layout cannot be verified by Vitest mocks; planner explicitly deferred via plan 04-04 Task 4.

#### 2. Toggle You ate (g) to equal Prepared (g) and verify total roughly doubles

**Test:** On the captured portion meal, change `You ate (g)` to match `Prepared (g)` (e.g., 506).
**Expected:** Displayed total roughly doubles compared to the 250g view.
**Why human:** DOM update on numeric input change against real data requires browser interaction.

#### 3. Open a non-portion meal and verify only the affordance is shown

**Test:** Capture *"had 200g paneer for lunch"*. Open its editor.
**Expected:** No portion inputs visible by default; only the small `✐ split portion (you ate part of this)` link is shown above the ingredient list. Click it — the two inputs appear, both pre-filled to `200`.
**Why human:** Reveal/hide UX flow on real backend data must be checked visually.

#### 4. Legacy meal: edit time only, save, inspect DB — portion columns must stay NULL

**Test:** Open a legacy meal logged before this phase shipped (or any meal where `prepared_total_g IS NULL`). Change ONLY the time field (do NOT touch the split-portion affordance). Click Save. Inspect the DB row.
**Expected:** `prepared_total_g` and `consumed_g` remain NULL on the row — no silent backfill.
**Why human:** End-to-end DB-state assertion against a pre-existing legacy row requires real backend; Vitest covers the wire body shape but not the persisted DB row.

#### 5. Round-trip identity check

**Test:** Open a portioned meal at 250g/506g, click Save without changes. Reload. Reopen.
**Expected:** Persisted kcal and ingredient rows match exactly after open→save→reopen with no edits (un-scale × scale = identity).
**Why human:** Cross-session persistence and identity invariant against real backend require browser verification.

#### 6. Typography matches design tokens

**Test:** Visual inspection of the portion row in browser DevTools.
**Expected:** Labels render in Inter (default sans); numeric input values render in JetBrains Mono (`font-mono`); `✐ split portion` link uses `text-text-muted` color.
**Why human:** Visual styling cannot be asserted by Vitest.

### Gaps Summary

No automated gaps found. All 7 phase-internal SPEC requirements and all 5 ROADMAP success criteria are satisfied by the codebase, the live SQLite schema, and the passing test suites (47 backend + 22 frontend = 69 tests).

The phase status is `human_needed` because plan 04-04 declared an end-of-phase `checkpoint:human-verify` block (gate=non-blocking) that has not yet been performed. The visual UAT items above must be completed by a human before phase completion. Per the verifier protocol decision tree (Step 9), even a 7/7 automated score routes to `human_needed` when the human verification section is non-empty.

#### Note on errant commit on `main`

`deferred-items.md` documents an errant commit `8d73cee` that landed on `refs/heads/main` during plan 04-01 execution due to a `cd /Users/arampalli/code/misc/jarvis` from inside the worktree. The same change was cherry-picked into the worktree branch as `a1f879d` and merged via the orchestrator. The recommended cleanup is `git reset --hard 1f92036` on `main`, but this is documentation hygiene (not a verification gap) — the live `main` branch contains the correct migration and the codebase verifies clean.

---

*Verified: 2026-05-20T11:20:00Z*
*Verifier: Claude (gsd-verifier)*
