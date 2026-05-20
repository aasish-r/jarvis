---
status: failed
phase: 04-portion-math
source: [04-VERIFICATION.md]
started: 2026-05-20T11:20:00Z
updated: 2026-05-20T12:35:00Z
---

## Current Test

UAT exposed a pre-existing data-pipeline gap that blocks portion-math editor verification.

## Tests

### 1. Capture portion meal via journal and verify editor shows portion row with parenthetical
expected: Editor displays `Total (250g of …g) NNN kcal` parenthetical and `Prepared (g)` / `You ate (g)` inputs with captured values; ingredient rows show recipe-view kcal (~530 for 200g paneer)
result: failed — see "Gaps" below

### 2. Toggle You ate (g) to equal Prepared (g) and verify total roughly doubles
expected: Going from 250g consumed/506g prepared to 506g/506g doubles displayed total kcal
result: blocked — depends on UAT 1

### 3. Open a non-portion meal (e.g. 'had 200g paneer for lunch') and verify only the ✐ split portion affordance is shown
expected: Two numeric inputs are hidden; clicking the link reveals them with both pre-filled to ingredient grams sum
result: blocked — depends on UAT 1

### 4. Open a legacy meal (logged before phase shipped), edit only time, save, then inspect DB
expected: `prepared_total_g` and `consumed_g` remain NULL on the row — no silent backfill
result: blocked — depends on UAT 1

### 5. Round-trip identity: open a portioned meal at 250g/506g, save without changes, reopen — values unchanged
expected: Persisted kcal and ingredient rows match exactly after open→save→reopen with no edits
result: blocked — depends on UAT 1

### 6. Confirm typography matches design tokens (Inter labels, JetBrains Mono numerics, text-text-muted affordance)
expected: Labels render in Inter; numeric input values render in JetBrains Mono; ✐ split portion link uses muted text color
result: blocked — depends on UAT 1

## Summary

total: 6
passed: 0
issues: 1
pending: 0
skipped: 0
blocked: 5

## Gaps

### Gap 1: Editor opens with empty ingredients and null portion fields on /fitness page
status: failed
discovered: 2026-05-20 dev-browser walkthrough (UAT 1)
severity: blocking-for-uat (pre-existing bug, exposed by phase 4 UAT)

**Symptom:** Click `Edit` on the salad meal on `/fitness?date=2026-05-20`. Editor opens but shows:
- `Total: 0 kcal` instead of `Total (250g of 502g) 415 kcal`
- No ingredients listed (4 should appear)
- `✐ split portion (you ate part of this)` link visible despite the meal having `prepared_total_g=501.5, consumed_g=250` — should default to OPEN with inputs prefilled

**Root cause:** `frontend/src/pages/Fitness.tsx:138-170` consumes `useFitnessDashboard(date)` and maps each `MealSummary` to a `NutritionLogWithIngredients` shape with HARDCODED `prepared_total_g: null`, `consumed_g: null`, `ingredients: []`.

The `/api/fitness/dashboard` endpoint returns only `ingredient_count` (a number), not the actual ingredients or portion fields (see `backend/app/domains/fitness/dashboard.py:177-188`). The `/api/fitness/meals?date=...` endpoint DOES return full data (confirmed via direct API call: salad has `prepared_total_g=501.5`, `consumed_g=250`, 4 ingredients with scaled kcal sum=414.8) — but the editor never reaches that code path.

This is a pre-existing bug, not introduced by Phase 4. The Phase 4 vitest tests in `DayMealsList.test.tsx` synthesize complete `NutritionLogWithIngredients` fixtures, so they pass; the live data pipeline is what's broken. This means the editor on /fitness has never been able to display ingredients — Phase 4 added correct portion-math behavior on top of an already-broken read path.

**Verified directly via API (confirms backend correctness):**
- `GET /api/fitness/meals?date=2026-05-20` returns the salad with `prepared_total_g: 501.5, consumed_g: 250, ingredients: [4 items], total_kcal: 414.8`
- Sum of ingredient kcal (414.8) === total_kcal (server stores SCALED rows per Plan 04-03 wire contract — correct)

**Suggested fix paths:**

*Option A (smaller, page-local):* Replace `useFitnessDashboard` with `getMeals(date)` for the meal list on /fitness. The dashboard query already returns `ingredient_count` and lightweight stats; the meal list itself should source from `/fitness/meals` which has the full data.

*Option B (broader):* Add `prepared_total_g`, `consumed_g`, and a serialized `ingredients` list to the dashboard payload. Larger response per request but consolidates round-trips.

Plan 04.1 should pick a path and implement it.
