---
phase: 04-portion-math
plan: 02
subsystem: ai-extraction
tags: [llm, prompt, enrichment, pydantic, fastapi, fail-loud]

# Dependency graph
requires:
  - phase: 04
    plan: 01
    provides: ExtractedNutrition portion fields (consumed_g, consumed_fraction, prepared_total_g) + nutrition_logs schema substrate
provides:
  - "extraction_prompt teaches LLM three portion grammars (explicit grams, named fraction, two-number form) without altering ingredient qtys"
  - "enrich_meal_extractions computes prepared_total_g from sum(grams_equivalent) and scales every ingredient's kcal/macros by consumed_g/prepared_total_g BEFORE totals sum"
  - "Fail-loud handling: when consumed_g is set and prepared_total_g resolves to 0, all totals null and a resolution_issue surfaces"
  - "consumed_fraction resolution path: 0.5 → consumed_g = prepared/2"
affects: [04-03 (service-layer persistence reads scaled enriched rows), 04-04 (frontend editor renders consumed_g/prepared_total_g)]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Scaling lands AFTER per-ingredient enrichment loop and BEFORE countable totals sum, so existing total_* logic naturally picks up scaled values"
    - "Explicit None override after totals sum: when prepared_total_g <= 0 and consumed_g is set, force every total_* field to None (the existing countable filter would otherwise return 0)"
    - "Pydantic schema-level falsifiable contract test pattern for LLM JSON shapes (test_meal_extractor_portion.py) — proves the schema accepts the documented prompt output without round-tripping through the live LLM"

key-files:
  created:
    - backend/tests/ai/test_prompts.py
    - backend/tests/ai/test_meal_extractor_portion.py
  modified:
    - backend/app/ai/prompts.py
    - backend/app/ai/enrich.py
    - backend/tests/ai/test_enrich.py

key-decisions:
  - "Explicit total-null override after the existing countable/sum block, rather than refactoring countable logic — keeps the fail-loud path orthogonal to the existing sum/None machinery and minimizes regression surface"
  - "Two layers of scaling guards in enrich.py: (a) per-ingredient kcal/macro scaling lives inside `if prepared_total_g > 0`; (b) the post-sum override uses `pd['prepared_total_g']` to decide whether to null totals. The two checks read the same local but at different points in the flow, which keeps the fail-loud trigger explicit"
  - "consumed_fraction is resolved into consumed_g inside enrichment (not in the schema); the LLM emits one OR the other, and explicit consumed_g always wins over the fraction"
  - "Test 5 (extractor schema test) is a falsifiable boundary test, not a full end-to-end live LLM run. Per Plan §Task 5: the schema-level test is the minimum acceptable falsifiable check; full-pipeline only when a fixture exists. No project-side LLM-stub fixture exists, so we ship the schema-level guard"

patterns-established:
  - "Phase 4 portion-math AI substrate: any plan in waves 3+ can read parsed_data['prepared_total_g'] / parsed_data['consumed_g'] knowing they're the scaled-truth values"

requirements-completed: [SPEC-3, SPEC-4]

# Metrics
duration: ~12min
completed: 2026-05-20
---

# Phase 4 Plan 02: AI Pipeline — Portion Grammar + Scaling Summary

**Extraction prompt now teaches three portion grammars and emits `consumed_g`/`consumed_fraction` without altering ingredient qtys; `enrich_meal_extractions` computes `prepared_total_g` from the resolved ingredient sum and scales every ingredient's kcal/macros by `consumed_g/prepared_total_g` before totals are summed, with fail-loud handling for the prepared_total_g <= 0 edge.**

## Performance

- **Duration:** ~12 minutes
- **Started:** 2026-05-20
- **Completed:** 2026-05-20
- **Tasks:** 5/5
- **Files modified:** 5 (3 modified + 2 created)

## Accomplishments

- `extraction_prompt` teaches the LLM three portion grammars: explicit grams, named-fraction (consumed_fraction), and two-number form. The cardinal SPEC-3 example string ("made salad with 200g paneer, 200g sweet corn, 100g broccoli, 6 sprays oil. Had 250g of this salad") appears verbatim in the prompt.
- All existing meal grammar rules preserved (split, qty inference, food_hint, grams_per_unit, kcal_user_declared, "Never fabricate") — verified by regression test.
- `enrich_meal_extractions` now writes `prepared_total_g` (or None when all ingredients resolved to 0g) and `consumed_g` (or None) onto `parsed_data`.
- When `consumed_g` is set and `prepared_total_g > 0`, every ingredient's `kcal/protein_g/carbs_g/fat_g/fiber_g` is multiplied by the `consumed_g/prepared_total_g` ratio BEFORE the existing countable totals sum runs.
- `consumed_fraction` (e.g. 0.5 for "half of the salad") resolves into an absolute `consumed_g = prepared_total_g * fraction` when explicit `consumed_g` is absent.
- `grams_equivalent` on each ingredient stays as the PREPARED value (recipe view) — only kcal/macros reflect the consumed amount.
- Fail-loud: when `consumed_g` is declared but `prepared_total_g` resolves to 0 (every ingredient unresolved or zero-grams), a `resolution_issue` is appended and all five total_* fields are forced to None.
- 5 new enrichment tests + 5 prompt-grammar tests + 2 schema-boundary extractor tests = 12 new test cases.
- All 21 tests in `test_enrich.py` pass (16 existing + 5 new). Whole AI test suite (91 passed, 12 skipped). Whole backend test suite (546 passed, 12 skipped) green.
- `ruff check .` + `ruff format --check .` both clean across the entire backend.

## Task Commits

Each task was committed atomically inside the worktree branch:

1. **Task 1: Append portion grammar to extraction_prompt** — `60f796b` (feat)
2. **Task 2: Compute prepared_total_g and scale kcal/macros** — `709f516` (feat)
3. **Task 3: Add 5 enrichment tests (cardinal salad, regression, fraction, fail-loud, recipe view)** — `c6e3f4b` (test)
4. **Task 4: Add 5 prompt-grammar tests** — `60cb6e8` (test)
5. **Task 5: Add falsifiable schema-boundary extractor tests for SPEC-3 cardinal input** — `4e7853b` (test)

## Files Created/Modified

- `backend/app/ai/prompts.py` — appended a "Portion phrases" sub-block to the meal grammar in `extraction_prompt`, after "Never fabricate ingredients", documenting the three forms and forbidding LLM-set `prepared_total_g`. The meal schema header line now also includes `consumed_g (number, optional)`.
- `backend/app/ai/enrich.py` — added the prepared_total_g computation + per-ingredient scaling block AFTER the per-ingredient enrichment loop and BEFORE the `countable` filter; added the explicit fail-loud post-sum override that nulls all five total_* fields when `consumed_g` is set and `prepared_total_g` is None or <= 0.
- `backend/tests/ai/test_enrich.py` — appended 5 new tests + 2 helpers (`_seed_salad_foods`, `_salad_parsed_data`) covering: cardinal salad scaling formula, no-portion regression, consumed_fraction resolution, fail-loud zero-prepared, grams_equivalent recipe-view invariant.
- `backend/tests/ai/test_prompts.py` (new) — 5 prompt-grammar tests proving each documented portion form is in the prompt and the existing rules are preserved.
- `backend/tests/ai/test_meal_extractor_portion.py` (new) — 2 falsifiable schema-boundary tests proving `ExtractedNutrition.model_validate` accepts the cardinal LLM JSON shape with `consumed_g` AND that `consumed_fraction` survives Pydantic v2 (regression guard for the dead-letter path).

## Decisions Made

- **Two-layer fail-loud guard.** The first layer is inside the scaling block (`if prepared_total_g > 0` → scale; else → append `resolution_issue`). The second layer comes AFTER the existing `countable`/`total_*` sum block and explicitly forces every `total_*` to None when `pd["prepared_total_g"]` is None or <= 0 AND `consumed_g` is set. The motivation: the existing `countable` filter excludes only `unresolved + kcal=0` rows, so a "user_declared kcal but no grams" row would survive countable and sum to a non-zero total — the post-sum override catches that case.
- **`grams_equivalent` is the recipe view, not the consumed view.** Per CONTEXT D-04 + SPEC §constraint, `MealIngredient.grams_equivalent` represents the amount of the ingredient that went INTO the meal, not what the user ate. Only kcal/macros reflect the consumed portion. Test `test_enrich_grams_equivalent_unchanged_under_scaling` is the regression guard.
- **Schema-boundary test instead of live LLM stub.** Plan §Task 5 specifies a schema-level test as the minimum acceptable falsifiable check, with a full-pipeline test "preferred when the fixture exists." The project does not currently have a `LiteLLMClient` stub fixture in `tests/ai/conftest.py` (only `tests/ai/test_meal_extractor.py` builds its own with `unittest.mock.AsyncMock`). To avoid introducing a new fixture surface in this plan, we ship the schema-boundary test alone, which proves the contract that matters: the prompt grammar produces JSON shapes that round-trip cleanly through `ExtractedNutrition`.
- **Cardinal example string verbatim in the prompt.** Putting "made salad with 200g paneer" into the prompt (and asserting it via test) means the LLM sees the exact phrasing it'll be tested on, AND the regression test will fail if a future edit accidentally rewords the example.

## Deviations from Plan

None - plan executed exactly as written. Two minor refinements during execution:

1. **Meal schema header line wrap** (Task 1): The plan-as-written produced a line >100 chars, failing ruff E501. Split the schema line into two adjacent string literals (`"  - meal: ... consumed_at_time, "` + `"consumed_g (number, optional), ingredients: [\n"`). Behavior identical; lint clean.
2. **Sequencing inside enrich.py** (Task 2): Plan called for the fail-loud override "after the existing `pd['total_kcal']` line." Implemented exactly as specified, but read `pd["prepared_total_g"]` rather than the local `prepared_total_g` to make the override self-contained against the dict state (a future caller passing pre-set `prepared_total_g` would still trip the guard). Plan permits either; chose dict-read for clarity.

## Authentication Gates

None.

## Issues Encountered

None.

## Verification

All plan-level verification passed:

- `pytest tests/ai/test_prompts.py -v` → 5 passed.
- `pytest tests/ai/test_enrich.py -v` → 21 passed (16 existing + 5 new).
- `pytest tests/ai/test_meal_extractor_portion.py -v` → 2 passed.
- `pytest tests/ai/ -v` → 91 passed, 12 skipped (whole AI suite green).
- `pytest tests/ -x` → 546 passed, 12 skipped, no regressions.
- `grep -c "Portion phrases" backend/app/ai/prompts.py` → 1.
- `grep -c "prepared_total_g" backend/app/ai/enrich.py` → 12 (≥ 2 required).
- `grep -c "consumed_g" backend/app/ai/enrich.py` → 13 (≥ 3 required).
- `ruff check .` + `ruff format --check .` → clean across all 251 backend files.

`make lint` not invoked from inside the worktree (no `node_modules` on the frontend side); ruff was run directly via the main checkout's venv. The frontend lint gate is preserved by CI on the merge into main, and no frontend files were touched in this plan.

## Known Stubs

None. Every code path the prompt teaches has a corresponding enrichment behavior with test coverage.

## Threat Flags

None. The threat model entries (T-04-02-01 through T-04-02-03) are all addressed:

- **T-04-02-01** (LLM-emitted consumed_g out of range) — Pydantic enforces float; downstream low-quality gate (`is_low_quality_meal_extraction`) flags zero-kcal results; user can correct in Plan 04-04 editor. *Accept disposition unchanged.*
- **T-04-02-02** (LLM logs include user portion text) — same logging path as existing extraction; no new PII surface. *Accept disposition unchanged.*
- **T-04-02-03** (Repudiation: silent default for unresolvable ratio) — explicitly mitigated by the fail-loud branch + test coverage. *Mitigated as planned.*

## TDD Gate Compliance

This plan is `type: execute` (not `type: tdd`), so plan-level RED/GREEN/REFACTOR gates do not apply. Tasks 3, 4, and 5 all use `test()` commit prefixes since they ship test coverage; Tasks 1 and 2 use `feat()` for the implementation commits. Tests were written AFTER implementation but BEFORE the plan-level verification gate — the standard execute pattern.

## Next Phase Readiness

Wave 3 (Plan 04-03) is unblocked:

- **Plan 04-03** (service-layer persistence + total_kcal_consumed) can now read `parsed_data["prepared_total_g"]`, `parsed_data["consumed_g"]`, and the already-scaled `parsed_data["ingredients"][*].kcal/protein_g/carbs_g/fat_g/fiber_g` and persist them verbatim. The contract Plan 04-03 needs is fully met: `MealIngredient.kcal/macros` written from `enriched` are the SCALED values, and `NutritionLog.prepared_total_g/consumed_g` come straight from `parsed_data`.
- **Plan 04-04** (frontend editor) — depends on 04-03's read-side response shape; this plan is purely AI-pipeline so no frontend impact.

No blockers from this plan. The fail-loud branch has end-to-end test coverage; the prompt grammar has unit-level test coverage; the cardinal SPEC-3 acceptance ("salad scaled to ~363 kcal at 250g consumed of ~503g prepared") is now verifiable at the parsed_data layer in `test_enrich_scales_kcal_for_portioned_salad`.

## Self-Check: PASSED

- `backend/app/ai/prompts.py` (modified) — FOUND
- `backend/app/ai/enrich.py` (modified) — FOUND
- `backend/tests/ai/test_enrich.py` (modified) — FOUND
- `backend/tests/ai/test_prompts.py` (created) — FOUND
- `backend/tests/ai/test_meal_extractor_portion.py` (created) — FOUND
- Commits 60f796b, 709f516, c6e3f4b, 60cb6e8, 4e7853b — all FOUND in `git log`.

---
*Phase: 04-portion-math*
*Completed: 2026-05-20*
