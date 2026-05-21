---
status: resolved
phase: 04-portion-math
source: [04-VERIFICATION.md]
started: 2026-05-20T11:20:00Z
updated: 2026-05-20T15:30:00Z
resolved_by: 04-05-SUMMARY.md
---

## Current Test

All 6 UAT items re-tested in dev-browser after Plan 04-05 closed Gap 1.

## Tests

### 1. Capture portion meal via journal and verify editor shows portion row with parenthetical
expected: Editor displays `Total (250g of …g) NNN kcal` parenthetical and `Prepared (g)` / `You ate (g)` inputs with captured values; ingredient rows show recipe-view kcal (~530 for 200g paneer)
result: passed — observed `Total (250g of 502g) 415 kcal`; recipe-view kcal: paneer 591.97/200g, sweet corn 191.97, broccoli 34.90, oil 13.24

### 2. Toggle You ate (g) to equal Prepared (g) and verify total roughly doubles
expected: Going from 250g consumed/506g prepared to 506g/506g doubles displayed total kcal
result: passed — total went 415 → 832 kcal in real time when You ate (g) was set to 501.5

### 3. Open a non-portion meal (e.g. 'had 200g paneer for lunch') and verify only the ✐ split portion affordance is shown
expected: Two numeric inputs are hidden; clicking the link reveals them with both pre-filled to ingredient grams sum
result: passed — captured 200g paneer; editor showed only the ✐ split portion link by default; click revealed Prepared/You ate both pre-filled to 200

### 4. Open a legacy meal (logged before phase shipped), edit only time, save, then inspect DB
expected: `prepared_total_g` and `consumed_g` remain NULL on the row — no silent backfill
result: passed — synthesized legacy row, edited only consumed_at_time to 08:30, saved; sqlite3 confirmed `prepared_total_g=NULL`, `consumed_g=NULL`, `consumed_at_time=08:30:00`

### 5. Round-trip identity: open a portioned meal at 250g/506g, save without changes, reopen — values unchanged
expected: Persisted kcal and ingredient rows match exactly after open→save→reopen with no edits
result: passed — recipe-view kcal `[591.9706, 191.9742, 34.9044, 13.2396]` and parenthetical `(250g of 502g) 415 kcal` matched byte-for-byte across save→reopen

### 6. Confirm typography matches design tokens (Inter labels, JetBrains Mono numerics, text-text-muted affordance)
expected: Labels render in Inter; numeric input values render in JetBrains Mono; ✐ split portion link uses muted text color
result: partial — labels in Inter (✓), affordance link computed `rgb(107, 101, 92)` = `--color-text-muted` (✓). However numeric inputs render Tailwind's default monospace stack rather than JetBrains Mono: `index.css:49` defines `--font-family-mono` but Tailwind 4's `font-mono` utility binds to `--font-mono`, so the alias is missed; JetBrains Mono is also not loaded as a webfont (only Inter and Fraunces are in `document.fonts`). Pre-existing token-system gap unrelated to Plan 04-05. Tracked as a follow-up; see Gaps section.

## Summary

total: 6
passed: 5
issues: 1
pending: 0
skipped: 0
blocked: 0

## Gaps

### Gap 1: Editor opens with empty ingredients and null portion fields on /fitness page
status: resolved
discovered: 2026-05-20 dev-browser walkthrough (UAT 1)
resolved: 2026-05-20 by Plan 04-05 (Option A — `useMealsByDate` page-local fix)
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

**Resolution (Plan 04-05):** Option A implemented. New `useMealsByDate(date)` React Query hook in `frontend/src/hooks/useMealsByDate.ts` backed by `getMeals(date)`. `frontend/src/pages/Fitness.tsx` now sources the meal list from the hook (full `NutritionLogWithIngredients` payload); the buggy `prepared_total_g: null`/`consumed_g: null`/`ingredients: []` projection is gone. Vitest 188 passing; tsc + eslint clean. Verified end-to-end in dev-browser against the local backend on 2026-05-20.

### Gap 2: `font-mono` utility falls back to default monospace stack instead of JetBrains Mono
status: open
discovered: 2026-05-20 dev-browser walkthrough (UAT 6) during Plan 04-05 verification
severity: cosmetic (pre-existing, not introduced by Plan 04-05)

**Symptom:** Numeric input values in the meal editor render in `ui-monospace, SFMono-Regular, Menlo, Monaco, ...` (Tailwind 4's default `font-mono` stack) rather than JetBrains Mono.

**Root cause:** Two coupled issues.
1. `frontend/src/index.css:49` defines `--font-family-mono: "JetBrains Mono", ui-monospace, monospace;` inside the Tailwind 4 `@theme` block, but Tailwind 4's `font-mono` utility binds to `--font-mono` (without `-family-`). The token name doesn't match what the utility looks up.
2. JetBrains Mono is never loaded as a webfont (`document.fonts` only contains Inter and Fraunces).

**Suggested fix:** Add a `<link>` to JetBrains Mono via Google Fonts (or self-host) and either rename the token to `--font-mono` or add an alias. Track as a separate UI-tokens cleanup phase, not a Plan 04-05 blocker.
