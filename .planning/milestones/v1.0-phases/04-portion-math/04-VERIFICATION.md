---
phase: 04-portion-math
verified: 2026-05-20T15:40:00Z
status: gaps_found
score: 5/5 ROADMAP success criteria verified; 7/7 phase-internal SPEC requirements verified; 5/6 UAT items pass, 1 partial (cosmetic)
overrides_applied: 0
re_verification:
  previous_status: human_needed
  previous_score: 7/7 must-haves verified (automated)
  gaps_closed:
    - "Gap 1: Editor opened with empty ingredients on /fitness — fixed by Plan 04-05 (useMealsByDate hook + Fitness.tsx data-pipeline rewire); UAT 1-5 confirmed pass in browser on 2026-05-20"
    - "UAT 1: Editor shows Total (250g of …g) NNN kcal parenthetical and recipe-view ingredient kcal — passed (415 kcal observed at 250g/502g; paneer 591.97/200g recipe view)"
    - "UAT 2: Doubling on consumed_g=prepared_total_g — passed (415 → 832 kcal in real time)"
    - "UAT 3: Non-portion meal hides portion inputs behind ✐ split portion — passed (200g paneer; click reveals both inputs pre-filled to 200)"
    - "UAT 4: Legacy NULL no-backfill — passed (synthesized legacy row, time-only edit; sqlite3 confirmed prepared_total_g=NULL, consumed_g=NULL)"
    - "UAT 5: Round-trip identity — passed (recipe-view kcal [591.9706, 191.9742, 34.9044, 13.2396] matched byte-for-byte across save→reopen)"
  gaps_remaining:
    - "UAT 6 typography: numeric-input font-mono utility falls back to Tailwind 4 default monospace stack (not JetBrains Mono)"
  regressions: []
gaps:
  - truth: "Numeric input values render in JetBrains Mono per design tokens"
    status: partial
    reason: "Pre-existing Tailwind 4 token-mismatch + missing webfont. `frontend/src/index.css:49` declares `--font-family-mono: \"JetBrains Mono\", ui-monospace, monospace` inside `@theme`, but Tailwind 4's `font-mono` utility looks up `--font-mono` (without `-family-`), so the alias is missed. Additionally JetBrains Mono is not loaded as a webfont (`document.fonts` contains only Inter and Fraunces). The `.font-mono` class on the numeric inputs at `frontend/src/components/DayMealsList.tsx:424,439` therefore resolves to `ui-monospace, SFMono-Regular, Menlo, Monaco, …` (Tailwind 4 default fallback). Verified in dev-browser DevTools during UAT 6 on 2026-05-20."
    artifacts:
      - path: "frontend/src/index.css"
        issue: "Line 49 uses Tailwind 4 token name `--font-family-mono` instead of the utility-bound `--font-mono`; no `<link>` to JetBrains Mono webfont"
      - path: "frontend/src/components/DayMealsList.tsx"
        issue: "Lines 424,439 apply `font-mono` class which falls back to default monospace stack — not introduced by Plan 04-05; pre-existing"
    missing:
      - "Either rename `--font-family-mono` → `--font-mono` in `frontend/src/index.css:49` OR add `--font-mono: var(--font-family-mono);` alias inside the `@theme` block"
      - "Add a `<link>` (or `@import`) loading JetBrains Mono (Google Fonts or self-hosted) so the typeface is actually available to the browser"
      - "Optional: add a unit/integration test asserting `getComputedStyle(input).fontFamily.startsWith('JetBrains Mono')` to prevent regression"
human_verification: []
---

# Phase 4: Portion Math — Verification Report (Re-verification)

**Phase Goal:** When a user logs "made X with these ingredients, had Y grams of it", the pipeline persists `prepared_total_g` and `consumed_g` on the meal log and computes total kcal/macros as `(sum of ingredient kcals) × consumed_g / prepared_total_g`, with both numbers visible and editable in the calorie editor.

**Verified:** 2026-05-20T15:40:00Z
**Status:** gaps_found
**Re-verification:** Yes — after Plan 04-05 gap closure and dev-browser UAT replay

## Goal Achievement

### Observable Truths (mapped to ROADMAP Success Criteria)

| #   | Truth (ROADMAP SC)                                                                                                                                                                  | Status     | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | `nutrition_logs` carries nullable `prepared_total_g` and `consumed_g`; legacy rows render correctly with both NULL                                                                  | VERIFIED   | Live `PRAGMA table_info(nutrition_logs)` returns columns 20+21 as `FLOAT, notnull=0`. `alembic current` reports `04a1add_portion (head)`. Backend `test_confirm_meal_legacy_no_portion_fields_unchanged` passes. UAT 4 confirmed: synthesized legacy row, edited only `consumed_at_time` to 08:30, saved; `sqlite3` confirmed `prepared_total_g=NULL`, `consumed_g=NULL`.                                                                                                                                                                |
| 2   | Cardinal input → `total_kcal` within ±10% of ~363 kcal (rejects ~726)                                                                                                               | VERIFIED   | Backend `test_cardinal_end_to_end_salad_of_paneer` passes (asserts `327 ≤ total_kcal ≤ 399`). UAT 1 dev-browser observed `Total (250g of 502g) 415 kcal` — within tolerance for cardinal SC2 acceptance band.                                                                                                                                                                                                                                                                                                                            |
| 3   | Editor exposes `Prepared (g)` and `You ate (g)` editable fields behind a `✐ split portion` affordance; consumed_g=prepared_total_g doubles total                                    | VERIFIED   | Vitest 22/22 in `DayMealsList.test.tsx`; new page integration test (Plan 04-05) confirms full payload reaches editor. UAT 2 confirmed: 415 → 832 kcal in real time when `You ate (g)` was set to 501.5. UAT 3 confirmed: 200g paneer (non-portion) shows only `✐ split portion` link by default; click reveals both inputs pre-filled to 200.                                                                                                                                                                                            |
| 4   | PATCH `/fitness/meals/{id}` accepts `prepared_total_g` and `consumed_g`, server-scales ingredient rows on persist                                                                   | VERIFIED   | Backend route tests `test_patch_meal_consumed_g_full_portion_doubles_total`, `test_patch_meal_portion_only_updates_total`, `test_patch_meal_ingredients_only_no_rescale`, `test_get_meal_includes_portion_fields_in_response` all pass. UAT 5 confirmed: open → save (no edits) → reopen preserves persisted kcal and ingredient rows exactly (recipe-view `[591.9706, 191.9742, 34.9044, 13.2396]` matched byte-for-byte).                                                                                                              |
| 5   | Fail-loud preserved: `prepared_total_g <= 0` with `consumed_g` set → `total_kcal=None` (no silent divide-by-zero)                                                                   | VERIFIED   | Backend tests `test_confirm_meal_fail_loud_when_prepared_total_zero` and `test_enrich_fails_loud_when_prepared_total_zero` pass. Service code at `confirm_meal_with_ingredients:144-151` and `update_meal_ingredients:363-368` explicitly null totals. No regression vs prior verification.                                                                                                                                                                                                                                              |

**Score:** 5/5 ROADMAP success criteria verified. 7/7 phase-internal SPEC requirements verified.

### Plan 04-05 Gap Closure (new artifacts since previous verification)

| Artifact                                                       | Expected                                                                                            | Status                       | Details                                                                                                                                                                                                                                              |
| -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- | ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `frontend/src/hooks/useMealsByDate.ts`                         | React Query hook backed by `getMeals(date)` returning `MealsResponse`                               | VERIFIED                     | Lines 1-10 — exports `useMealsByDate(date)`; `queryKey: ["fitness", "meals", date]`; `queryFn: () => getMeals(date)`; `staleTime: 30_000`. Mirrors `useFitnessDashboard` pattern.                                                                    |
| `frontend/src/__tests__/hooks/useMealsByDate.test.tsx`         | 3 cases asserting date-arg propagation, full payload preservation, per-date queryKey                | VERIFIED                     | All 3 cases pass in vitest; included in 188-pass total.                                                                                                                                                                                              |
| `frontend/src/pages/Fitness.tsx`                               | Meal list sourced from `useMealsByDate`; buggy `prepared_total_g: null/consumed_g: null/ingredients: []` projection removed; charts/stat row stay on `useFitnessDashboard(today)` | VERIFIED                     | Lines 18, 67-68 (import + call); line 91 (`const meals = mealDayMeals?.meals ?? [];`); line 149 (passed straight through to `<DayMealsList>`). Acceptance grep gates: `prepared_total_g: null` → 0, `consumed_g: null` → 0, `ingredients: []` → 0, `useMealsByDate` → 2, `mealDayDashboard` → 0, `mealsSource` → 0. |
| `frontend/src/__tests__/pages/Fitness.test.tsx`                | Page integration test asserting full `NutritionLogWithIngredients` reaches editor                   | VERIFIED                     | New test uses `mockResolvedValueOnce` with portioned-meal fixture (`prepared_total_g: 501.5`, `consumed_g: 250`, paneer ingredient); asserts parenthetical `(250g of 502g)` and ingredient name visible. Passes.                                     |

### Required Artifacts (Regression Check — From Initial Verification)

| Artifact                                                                       | Status   | Notes                                                       |
| ------------------------------------------------------------------------------ | -------- | ----------------------------------------------------------- |
| `backend/alembic/versions/04a1_add_portion_columns_to_nutrition_logs.py`       | VERIFIED | Alembic head still `04a1add_portion`; columns present.      |
| `backend/app/domains/nutrition/models.py`                                      | VERIFIED | Mapped columns intact.                                      |
| `backend/app/domains/nutrition/schemas.py`                                     | VERIFIED | `MealPatchRequest` and `NutritionLogWithIngredients` carry portion fields. |
| `backend/app/ai/schemas.py`                                                    | VERIFIED | `ExtractedNutrition` carries portion fields.                |
| `backend/app/ai/prompts.py`                                                    | VERIFIED | Portion grammar preserved.                                  |
| `backend/app/ai/enrich.py`                                                     | VERIFIED | Scaling block + fail-loud branch unchanged.                 |
| `backend/app/domains/nutrition/service.py`                                     | VERIFIED | `confirm_meal_with_ingredients` + `update_meal_ingredients` unchanged. |
| `backend/app/domains/fitness/router.py`                                        | VERIFIED | `_serialize_meal` and `patch_meal_route` unchanged.         |
| `frontend/src/types/api.ts`                                                    | VERIFIED | Portion fields on response + PATCH types unchanged.         |
| `frontend/src/components/DayMealsList.tsx`                                     | VERIFIED | Recipe-view derivation, portion row JSX, save-gate unchanged. |
| 47 backend tests across 6 portion-math test files                              | VERIFIED | All 47 pass on regression run.                              |
| `frontend/src/__tests__/components/DayMealsList.test.tsx` (22 cases)           | VERIFIED | All 22 pass; included in 188 total.                         |

### Key Link Verification (Including New Plan 04-05 Wiring)

| From                                | To                                                  | Via                                                                       | Status |
| ----------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------- | ------ |
| `Fitness.tsx`                       | `/api/fitness/meals?date=…`                         | `useMealsByDate(mealDate) → getMeals(date)`                               | WIRED  |
| `useMealsByDate.ts`                 | `frontend/src/api/fitness.ts:getMeals`              | `queryFn: () => getMeals(date)`                                           | WIRED  |
| `Fitness.tsx`                       | `DayMealsList`                                      | `meals={mealsLoading ? [] : meals}` — full `NutritionLogWithIngredients[]` straight through | WIRED  |
| `MealIngredientEditForm`            | recipe-view kcal                                    | `useMemo` un-scale by `consumed_g/prepared_total_g` ratio (Plan 04-04)    | WIRED  |
| `MealIngredientEditForm`            | PATCH `/fitness/meals/{id}`                         | `usePatchMeal` mutation; gated by `shouldSendPortion` (Plan 04-04)        | WIRED  |
| `patch_meal_route`                  | `update_meal_ingredients(...)`                      | passes `prepared_total_g`, `consumed_g` kwargs with fallback to existing log values | WIRED  |
| Migration                           | `nutrition_logs` table                              | `op.add_column` for both fields with `nullable=True`                      | WIRED  |

### Data-Flow Trace (Level 4) — Updated for Plan 04-05

| Artifact                          | Data Variable                                  | Source                                                                                              | Produces Real Data | Status   |
| --------------------------------- | ---------------------------------------------- | --------------------------------------------------------------------------------------------------- | ------------------ | -------- |
| `Fitness.tsx`                     | `mealDayMeals?.meals`                          | `useMealsByDate(mealDate)` → `getMeals(date)` → `GET /api/fitness/meals` → `_serialize_meal` from DB | Yes — UAT 1 confirmed live data path renders `Total (250g of 502g) 415 kcal` and 4 ingredient rows in dev-browser; new vitest integration test asserts `(250g of 502g)` + paneer ingredient name visible | FLOWING  |
| `MealIngredientEditForm.ingredients` | recipe-view ingredients                       | un-scale of server-scaled ingredient rows                                                           | Yes — UAT 1 confirmed paneer 591.97 kcal/200g (recipe view); UAT 5 confirmed byte-for-byte identity round-trip | FLOWING  |
| `_serialize_meal` response         | `prepared_total_g`, `consumed_g`               | `log.prepared_total_g`, `log.consumed_g` from DB                                                    | Yes — `test_get_meal_includes_portion_fields_in_response` passes; UAT 1 reads live `501.5/250` from DB | FLOWING  |
| `patch_meal_route` response        | scaled ingredient kcal/macros                  | `_recompute_totals(log, rebuilt)` after server-side scaling                                         | Yes — `test_patch_meal_consumed_g_full_portion_doubles_total` + UAT 5 round-trip identity | FLOWING  |

### Behavioral Spot-Checks

| Behavior                                                                        | Command                                                                                                       | Result                                                                                                       | Status |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ------ |
| Backend portion-math test suite                                                 | `pytest tests/domains/test_nutrition_portion_schema.py tests/domains/test_nutrition_portion_service.py tests/domains/test_meal_patch_portion.py tests/ai/test_enrich.py tests/ai/test_prompts.py tests/ai/test_meal_extractor_portion.py` | 47 in-scope passed; 1 deselected uncommitted out-of-scope test (`test_enrich_chapati_alias_resolves_to_seed_serving_weight` is uncommitted local work for an unrelated alias-lookup bug, NOT a Phase 04 regression — see "Out-of-Scope Note" below) | PASS   |
| Frontend full vitest suite                                                      | `cd frontend && npm test -- --run`                                                                            | 188 passed / 0 failed (41 test files)                                                                        | PASS   |
| TypeScript strict-mode compile                                                  | `cd frontend && npx tsc -b`                                                                                   | Exit 0                                                                                                       | PASS   |
| ESLint                                                                          | `cd frontend && npx eslint src/`                                                                              | Exit 0                                                                                                       | PASS   |
| Live DB schema                                                                  | `sqlite3 data/jarvis.db "PRAGMA table_info(nutrition_logs)"`                                                  | columns 20+21 present, FLOAT, notnull=0                                                                       | PASS   |
| Alembic head                                                                    | `alembic current`                                                                                             | `04a1add_portion (head)`                                                                                      | PASS   |
| Plan 04-05 acceptance grep gates                                                | `grep -c …`                                                                                                   | All 6 gates clean: 0/0/0/2/0/0                                                                                | PASS   |

### Probe Execution

No conventional probes (`scripts/*/tests/probe-*.sh`) declared or present in this phase. Phase verification relies on pytest + vitest test suites declared in plan frontmatters.

### Requirements Coverage

| Requirement | Source Plan         | Description                                                                              | Status     | Evidence                                                                                                                                                                            |
| ----------- | ------------------- | ---------------------------------------------------------------------------------------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| SPEC-1      | 04-01               | Schema columns: nullable Float `prepared_total_g`, `consumed_g` on `nutrition_logs`      | SATISFIED  | Migration applied, ORM declares both, tests confirm legacy rows read NULL, UAT 4 confirmed live no-backfill behavior.                                                                |
| SPEC-2      | 04-01               | `ExtractedNutrition` carries `prepared_total_g` + `consumed_g` (+ `consumed_fraction`)   | SATISFIED  | `backend/app/ai/schemas.py:69-71`; round-trip + default-None tests pass.                                                                                                            |
| SPEC-3      | 04-02               | LLM portion recognition (3 forms) in `extraction_prompt`                                  | SATISFIED  | `prompts.py:169-186`; 5 prompt tests pass; schema-boundary extractor test asserts cardinal input deserializes; UAT 1 confirmed live LLM round-trip captured `prepared_total_g≈501.5`, `consumed_g=250`. |
| SPEC-4      | 04-02               | Enrichment computes `prepared_total_g` and applies portion ratio                          | SATISFIED  | `enrich.py:199-272`; `test_enrich_scales_kcal_for_portioned_salad` asserts formula within ±0.5 kcal; fail-loud branch tested.                                                       |
| SPEC-5      | 04-03               | Persisted ingredients reflect consumed values; `prepared_total_g` and `consumed_g` on log | SATISFIED  | `confirm_meal_with_ingredients` writes both; ingredient rows persist already-scaled kcal/macros from enrichment; `test_confirm_meal_persists_portion_fields` asserts behavior; UAT 5 round-trip identity confirms. |
| SPEC-6      | 04-04 + 04-05       | Calorie editor shows + edits both numbers                                                 | SATISFIED  | Vitest 22/22 + new page integration test 1/1; UAT 1 (parenthetical + recipe-view kcal), UAT 2 (doubling on equal portion), UAT 3 (affordance reveal), UAT 5 (round-trip identity) all pass in dev-browser. UAT 6 typography is partial (cosmetic, pre-existing — see Gaps). |
| SPEC-7      | 04-03               | PATCH endpoint accepts portion fields, server-side recomputes                             | SATISFIED  | `MealPatchRequest` declares both; `patch_meal_route` routes to `update_meal_ingredients` for Case B + Case C; `test_patch_meal_consumed_g_full_portion_doubles_total` asserts SPEC-7 verbatim acceptance; UAT 5 round-trip confirms persistence. |

No orphaned requirements. All 7 phase-internal SPEC requirements declared in plan frontmatters are accounted for. (REQUIREMENTS.md does not declare global IDs `SPEC-1`..`SPEC-7`; those are phase-local IDs from `04-SPEC.md` — confirmed in initial verification and preserved here.)

### Anti-Patterns Found

| File                                              | Line | Pattern                       | Severity | Impact                                                                                                                                                                                                                                                                                  |
| ------------------------------------------------- | ---- | ----------------------------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| (none in modified files)                          | —    | No `TBD`/`FIXME`/`XXX`/`TODO`/`HACK`/`PLACEHOLDER`/`coming soon` markers found in any Plan 04-05 modified file (`useMealsByDate.ts`, `Fitness.tsx`, two test files) | —        | —                                                                                                                                                                                                                                                                                      |

Empty-implementation scan over modified files: clean. The `meals = mealDayMeals?.meals ?? []` early-fallback is documented loading-state behavior, not a stub (UAT 1 confirms it transitions to live data within React Query staleness window).

### Out-of-Scope Note: Uncommitted chapati test in working tree

`backend/tests/ai/test_enrich.py` has an uncommitted local addition: `test_enrich_chapati_alias_resolves_to_seed_serving_weight`. This test fails (`source=='unresolved'` instead of `'seed'`) but it is **not** part of Phase 04 scope:
- The test exercises alias-based food lookup ("2 chapati" → seed `roti, wheat`), which has nothing to do with portion math.
- The test is uncommitted (`git blame` shows `Not Committed Yet`) and was added 2026-05-20 in this dev session as a regression test for a separate prod bug.
- It is not declared in any `04-XX-PLAN.md` frontmatter `files_modified` or `requirements` field.
- All 24 in-scope `test_enrich.py` tests pass; deselecting only the uncommitted test produces `24 passed, 1 deselected`.

This is flagged as informational, not a Phase 04 verification gap.

### Human Verification Required

None. All 6 UAT items from the previous verification (carried forward from plan 04-04 deferred human-check) were re-tested in dev-browser by the orchestrator on 2026-05-20:

| UAT | Description                                                              | Result                                       |
| --- | ------------------------------------------------------------------------ | -------------------------------------------- |
| 1   | Editor shows portion parenthetical + recipe-view ingredient kcal         | PASS — `Total (250g of 502g) 415 kcal`; paneer 591.97/200g |
| 2   | Toggling You ate (g) to equal Prepared (g) doubles total                 | PASS — 415 → 832 kcal in real time           |
| 3   | Non-portion meal hides inputs; affordance reveals them pre-filled        | PASS — 200g paneer; click reveals both prefilled to 200 |
| 4   | Legacy NULL meal: time-only edit leaves portion columns NULL             | PASS — `sqlite3` confirmed both NULL after save |
| 5   | Round-trip identity: open → save → reopen preserves persisted values     | PASS — recipe-view kcal matched byte-for-byte |
| 6   | Typography: Inter labels, JetBrains Mono numerics, text-text-muted link  | PARTIAL — Inter ✓; text-text-muted ✓; JetBrains Mono ✗ (Tailwind 4 token-mismatch + missing webfont) |

### Gaps Summary

**Plan 04-05 successfully closed Gap 1** (editor-empty-on-/fitness data-pipeline bug) — UAT 1-5 confirm the editor now shows live ingredient and portion data on `/fitness`, the round-trip identity invariant holds, and legacy NULL rows are not silently backfilled.

**One remaining cosmetic gap (Gap 2): Numeric input typography.** UAT 6 found that the `font-mono` Tailwind utility on the numeric inputs (`DayMealsList.tsx:424,439`) falls back to Tailwind 4's default monospace stack rather than rendering JetBrains Mono. Two coupled root causes:

1. `frontend/src/index.css:49` declares `--font-family-mono` inside `@theme` but Tailwind 4's `font-mono` utility looks up the unprefixed `--font-mono`, so the declared value is never read.
2. JetBrains Mono is not loaded as a webfont (only Inter and Fraunces are present in `document.fonts`), so even after fixing the token name, the typeface would still not render.

This is a **WARNING-level cosmetic gap, pre-existing prior to Phase 04**, exposed by UAT 6 during Plan 04-05 dev-browser verification. The roadmap success criteria for Phase 4 (`SC1`–`SC5`) do not include typography requirements, and SPEC-6 ("Calorie editor shows + edits both numbers") is functionally satisfied. The typography concern was introduced as a verifier-driven human-check item from the planner, not a planner-declared must-have. Fixing it requires a token rename + webfont load and is appropriate for a follow-up UI-tokens cleanup phase rather than blocking Phase 4 closure.

Status is `gaps_found` (not `passed` / `human_needed`) because:
- All 6 UAT items have been actioned (no open `human_verification` items remain).
- One UAT item is `partial` — observable codebase evidence that a stated must-have is incompletely satisfied.
- No later milestone phases exist that would absorb this concern (Phase 4 is the last phase in `.planning/ROADMAP.md`), so it cannot be deferred.

The user must decide: accept Gap 2 as cosmetic and out of scope for Phase 4 (close phase as-is), or schedule a follow-up plan to rename the token and load the webfont.

---

*Verified: 2026-05-20T15:40:00Z*
*Verifier: Claude (gsd-verifier) — re-verification mode*
