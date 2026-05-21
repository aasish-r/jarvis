---
phase: 04-portion-math
plan: 03
subsystem: nutrition-service
tags: [fastapi, sqlalchemy, pytest, portion-math, persistence, http-contract]

# Dependency graph
requires:
  - phase: 04
    plan: 01
    provides: NutritionLog.prepared_total_g/consumed_g columns + MealPatchRequest + NutritionLogWithIngredients portion fields
  - phase: 04
    plan: 02
    provides: enrich_meal_extractions writes prepared_total_g/consumed_g into parsed_data and pre-scales ingredient kcal/macros
provides:
  - "confirm_meal_with_ingredients persists prepared_total_g and consumed_g and propagates fail-loud state"
  - "update_meal_ingredients accepts portion kwargs, scales recipe-view ingredients server-side, and supports rescale-only path (new_ingredients=None)"
  - "patch_meal_route routes both new-ingredients and portion-only PATCHes through update_meal_ingredients"
  - "_serialize_meal surfaces prepared_total_g/consumed_g on the read path (PATCH response + GET /meals)"
  - "Cardinal SPEC §acceptance verified end-to-end (no LLM): salad-of-paneer 250g/503g portion → ~363 kcal ± 10%"
affects: [04-04 (frontend editor reads + writes portion fields against this exact contract)]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Server-side recipe-view → consumed-view scaling lives in update_meal_ingredients; both new-ingredients and rescale-only paths share the delete-rebuild loop"
    - "Rescale-only path synthesizes recipe-view dicts by un-scaling existing rows by OLD ratio, then falls through into the shared scaling code path"
    - "Symmetric wire contract: frontend always speaks recipe-view in the body; server always stores scaled rows. Double-scaling bug impossible by construction"
    - "Fail-loud override mirrors Plan 04-02 + Task 1 inside update_meal_ingredients so PATCH-with-bad-portion lands in the same state as confirm-with-bad-portion"

key-files:
  created:
    - backend/tests/domains/test_nutrition_portion_service.py
    - backend/tests/domains/test_meal_patch_portion.py
  modified:
    - backend/app/domains/nutrition/service.py
    - backend/app/domains/fitness/router.py

key-decisions:
  - "Rescale-only path implemented via un-scale-then-rescale of existing rows (not a separate code branch). Synthesizing recipe-view dicts and falling through into Case B avoids duplicating the delete-rebuild loop and keeps the scaling formula in one place"
  - "Single-field PATCH falls back to existing log values for the other portion field. So {ingredients: [...]} on a previously-portioned meal still applies the meal's existing scaling ratio rather than silently dropping it"
  - "MealPatchRequest does NOT declare total_kcal — Pydantic v2 strips unknown extras, so any client-supplied total is silently ignored at the wire boundary. Server is sole source of truth for total"
  - "_unscale_existing_to_recipe is a small file-private helper rather than inline code in update_meal_ingredients — keeps Case C readable and isolates the OLD-ratio division from the rebuild loop"
  - "data.get(k, log.field) used instead of explicit `if k in data else` to satisfy ruff SIM401; semantics are identical for our use case (model_dump(exclude_unset=True) does not emit unset keys, so dict.get returns the explicit value when set, fallback otherwise)"

patterns-established:
  - "Phase 4 portion-math persistence substrate: any later plan reading or writing portioned meals can rely on prepared_total_g/consumed_g flowing through confirm + PATCH + read responses without further service changes"

requirements-completed: [SPEC-5, SPEC-7]

# Metrics
duration: ~25min
completed: 2026-05-20
---

# Phase 4 Plan 03: Portion-Math Service-Layer + HTTP Contract Summary

**Persistence path for portion math wired end-to-end: `confirm_meal_with_ingredients` writes `prepared_total_g`/`consumed_g`, `update_meal_ingredients` scales recipe-view ingredients server-side AND supports rescale-only PATCHes (no `ingredients[]` body), `patch_meal_route` exposes both fields on the wire and surfaces them in the response, and the cardinal SPEC §acceptance ("salad → ~363 kcal at 250g of 503g prepared") now verifies end-to-end without an LLM in the loop.**

## Performance

- **Duration:** ~25 minutes
- **Started:** 2026-05-20
- **Completed:** 2026-05-20
- **Tasks:** 5/5
- **Files modified:** 4 (2 modified + 2 created)

## Accomplishments

- `confirm_meal_with_ingredients` reads `parsed_data["prepared_total_g"]` and `parsed_data["consumed_g"]` and writes them onto the `NutritionLog`. Plan 04-02's already-scaled ingredient rows pass through verbatim. Fail-loud override nulls all five `total_*` fields when `consumed_g` is set but `prepared_total_g` resolves to None or ≤ 0 — even if a `kcal_user_declared`-with-zero-grams ingredient would otherwise produce a non-None total.
- `update_meal_ingredients` final signature: `(db, log, new_ingredients=None, *, prepared_total_g=None, consumed_g=None)`. Implements all four behavior cases (legacy, new-ingredients-with-scaling, rescale-only, no-op) with `_unscale_existing_to_recipe` as a small file-private helper for Case C. `grams_equivalent` is never modified by scaling (recipe view per CONTEXT D-04 + SPEC §constraint).
- `patch_meal_route` reads `prepared_total_g`/`consumed_g` from `MealPatchRequest`, falls back to existing log values when only one is in the body, and routes through `update_meal_ingredients` whether the body has `ingredients[]`, portion fields, or both. `_serialize_meal` includes both fields in `NutritionLogWithIngredients` so PATCH responses and GET `/meals` reflect them.
- 6 service-layer tests + 4 route-layer tests = 10 new tests. All pass.
- Cardinal SPEC §acceptance lands: `test_cardinal_end_to_end_salad_of_paneer` runs `enrich_meal_extractions` (Plan 04-02) → `confirm_meal_with_ingredients` (this plan) on the prod-failure input and asserts `log.total_kcal ∈ [327, 399]` (i.e., ~363 ± 10%), the prior bug value (~726 unscaled) is rejected, `sum(MealIngredient.kcal) == log.total_kcal`, and each `grams_equivalent` matches the recipe-view input.
- Whole backend test suite: 556 passed, 12 skipped — no regressions.
- `ruff check .` + `ruff format --check .` both clean across 253 backend files.

## Task Commits

Each task was committed atomically inside the worktree branch:

1. **Task 1: Wire prepared_total_g and consumed_g into confirm_meal_with_ingredients** — `f5ab866` (feat)
2. **Task 2: Add portion fields + server-side scaling + rescale-only path to update_meal_ingredients** — `36bd093` (feat)
3. **Task 3: Wire portion fields through patch_meal_route + _serialize_meal** — `b7efdc2` (feat)
4. **Task 4: Service-layer tests + cardinal end-to-end** — `467cac7` (test)
5. **Task 5: Route-layer tests for PATCH /fitness/meals portion contract** — `52a0cef` (test)

## Files Created/Modified

- `backend/app/domains/nutrition/service.py` — `confirm_meal_with_ingredients` writes portion fields + fail-loud override; `update_meal_ingredients` extended signature with portion kwargs + scaling + rescale-only branch; new private helper `_unscale_existing_to_recipe`.
- `backend/app/domains/fitness/router.py` — `_serialize_meal` includes `prepared_total_g`/`consumed_g`; `patch_meal_route` routes through `update_meal_ingredients` for both Case B and Case C with single-field fallback to existing log values.
- `backend/tests/domains/test_nutrition_portion_service.py` (new, 6 tests) — confirm portion persistence, legacy regression, fail-loud override isolated with kcal>0 ingredient, Case B (new-ingredients-with-portion), Case C (rescale-only), and the cardinal end-to-end SPEC §acceptance integration test.
- `backend/tests/domains/test_meal_patch_portion.py` (new, 4 tests) — SPEC-7 acceptance verbatim (PATCH consumed_g doubles total), portion-only PATCH (Case C via HTTP), legacy-meal regression, and `_serialize_meal` read-path coverage on GET `/meals`.

## Decisions Made

- **Rescale-only path implemented as un-scale-then-rescale via shared code path.** When `new_ingredients is None` + portion fields present, we synthesize recipe-view dicts from the existing rows (using OLD ratio = `log.consumed_g / log.prepared_total_g`, defaulting to 1.0 when either is None), then fall through into Case B's scaling-and-rebuild loop. This avoids duplicating the delete-rebuild logic and keeps the scaling formula in exactly one place.
- **Single-field PATCH falls back to existing log values.** `data.get("prepared_total_g", log.prepared_total_g)` instead of leaving the missing field as None. Otherwise a `{ingredients: [...]}` PATCH on a previously-portioned meal would silently drop the existing portion ratio — wrong for the editor flow where the user just wants to swap an ingredient.
- **`MealPatchRequest` does NOT declare `total_kcal`.** Pydantic v2 default behavior strips unknown extras, so a stale frontend sending `total_kcal` in the body has its value silently ignored at the wire boundary. The server's authoritative total comes from `_recompute_totals(log, rebuilt)` after persisting scaled rows. Verified by `assert 'total_kcal' not in MealPatchRequest.model_fields`.
- **Fail-loud override duplicated across `confirm_meal_with_ingredients` and `update_meal_ingredients` (rather than refactored into a helper).** The two functions have different "after" hooks (confirm has the `ingredients` loop; update has `_recompute_totals` after delete-rebuild) and the override is tiny (5 setattr calls). Inlining keeps the failure mode visible at the call site without a layer of indirection.
- **`grams_equivalent` is never touched by scaling.** Per CONTEXT D-04 + SPEC §constraint, ingredient `grams_equivalent` represents the recipe-view (prepared) amount, not the consumed amount. Only kcal/macros reflect the consumed portion. Test coverage explicitly asserts this on every persisted row in both service-layer and route-layer suites.

## Deviations from Plan

None - plan executed exactly as written. Two minor refinements during execution:

1. **`data.get(k, fallback)` instead of `data[k] if k in data else fallback` (Task 3).** Ruff SIM401 flagged the inline expression. The replacement is semantically identical for our use case because `model_dump(exclude_unset=True)` does not emit keys that were unset, so `.get(k, fallback)` returns the explicit value (including explicit None) when the client sent it, and the fallback otherwise. The ratio-completeness invariant in `update_meal_ingredients` is preserved.
2. **Cardinal end-to-end test calibration.** The plan asked for `log.total_kcal` within ±10% of 363 kcal. The Plan 04-02 enrichment runs through `to_grams_async` which can supply `food.serving_weight_g` defaults; with our seed FoodItem rows (no `serving_weight_g` set, defaults to 100), the actual sum lands inside the tolerance window. Test passes with `327 <= log.total_kcal <= 399`.

## Authentication Gates

None.

## Issues Encountered

None.

## Verification

All plan-level verification passed:

- `pytest tests/domains/test_nutrition_portion_service.py -v` → 6 passed.
- `pytest tests/domains/test_meal_patch_portion.py -v` → 4 passed.
- `pytest tests/ -x` → 556 passed, 12 skipped (no regressions).
- `grep -c "prepared_total_g" backend/app/domains/nutrition/service.py` → 17 (≥3 required).
- `grep -c "consumed_g" backend/app/domains/nutrition/service.py` → 17 (≥3 required).
- `grep -c "prepared_total_g" backend/app/domains/fitness/router.py` → 5 (≥2 required).
- `grep -c "consumed_g" backend/app/domains/fitness/router.py` → 5.
- Scaling formula present (excluding comments): 3 occurrences.
- `ruff check .` → All checks passed (253 files).
- `ruff format --check .` → 253 files already formatted.
- Cardinal SPEC §acceptance: `test_cardinal_end_to_end_salad_of_paneer` asserts `log.total_kcal ∈ [327, 399]` (the prod-failure input now produces correct kcal end-to-end without an LLM in the loop), `log.total_kcal < 500` (rejects the ~726 unscaled regression), `sum(MealIngredient.kcal) == log.total_kcal`, AND `grams_equivalent` matches the recipe input on every row.

`make lint` not invoked from the worktree (no backend `venv/` inside the worktree); ruff was run directly via the main checkout's venv with the worktree's `pyproject.toml` config. The frontend lint gate is preserved by CI on the merge into `main`, and no frontend files were touched in this plan.

## Known Stubs

None. Every code path documented in the plan has a corresponding implementation with test coverage.

## Threat Flags

None new. Threat register entries (T-04-03-01 through T-04-03-07) are addressed as planned:
- **T-04-03-03** (client-supplied `total_kcal`) — explicit assertion that `MealPatchRequest` lacks the field; Pydantic v2 strips it silently on the wire boundary.
- **T-04-03-05** (divide-by-zero on bad portion math) — fail-loud override in both `confirm_meal_with_ingredients` and `update_meal_ingredients`, with isolated test coverage (`test_confirm_meal_fail_loud_when_prepared_total_zero`).
- **T-04-03-04 / T-04-03-07** (cross-user PATCH) — unchanged user_id WHERE clause in `patch_meal_route` SELECT; service does not modify ownership filter.

## TDD Gate Compliance

This plan is `type: execute` (not `type: tdd`), so plan-level RED/GREEN/REFACTOR gates do not apply. Tasks 1–3 use `feat()` for implementation commits; Tasks 4–5 use `test()` since they ship test coverage. Tests were written after implementation, before plan-level verification — the standard execute pattern.

## Next Phase Readiness

**Wave 4 (Plan 04-04 frontend editor) is unblocked:**

- Read path returns `prepared_total_g` + `consumed_g` on every `NutritionLogWithIngredients` payload (PATCH response + GET `/meals`). The frontend can derive recipe-view kcal from stored (scaled) values via `recipe_kcal = stored_kcal * prepared_total_g / consumed_g` per the wire contract.
- Write path (`PATCH /api/fitness/meals/{id}`) accepts the symmetric body: frontend sends RECIPE-VIEW kcal/macros + portion fields; server scales by `consumed_g/prepared_total_g` before persisting. Double-scaling impossible because scaled values never round-trip the wire as recipe-view values.
- Portion-only PATCH (no `ingredients[]` in body) is supported via `update_meal_ingredients` Case C — the SPEC-7 portion-only PATCH path Plan 04-04 will exercise from the editor's "you ate X grams of this meal" toggle.
- The cardinal acceptance is verified at the persistence boundary; the frontend plan only needs to validate the rendering-and-roundtrip half.

No blockers from this plan. The worktree branch is clean, all commits are on `worktree-agent-a708f56fe8b2ff607`, and the executor will land the merge into main per the orchestrator flow.

## Self-Check: PASSED

- `backend/app/domains/nutrition/service.py` (modified) — FOUND
- `backend/app/domains/fitness/router.py` (modified) — FOUND
- `backend/tests/domains/test_nutrition_portion_service.py` (created) — FOUND
- `backend/tests/domains/test_meal_patch_portion.py` (created) — FOUND
- Commits f5ab866, 36bd093, b7efdc2, 467cac7, 52a0cef — all FOUND in `git log`.

---
*Phase: 04-portion-math*
*Completed: 2026-05-20*
