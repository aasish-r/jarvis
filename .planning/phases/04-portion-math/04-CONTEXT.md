# Phase 4: Portion Math — Context

**Gathered:** 2026-05-20
**Status:** Ready for planning

<domain>
## Phase Boundary

Add `prepared_total_g` and `consumed_g` portion math to the meal pipeline so that "made X with these ingredients, had Y grams of it" inputs persist correct calories. Schema → extraction prompt → enrichment scaling → ingredient editor field → PATCH endpoint. Saved-meals registry and "yesterday's X" recall are deliberately deferred to a follow-on phase.

</domain>

<spec_lock>
## Locked Requirements (from SPEC.md)

`.planning/phases/04-portion-math/04-SPEC.md` — **MUST be read before planning.** 7 falsifiable requirements + 9 acceptance checkboxes are locked. The decisions below are HOW to implement those requirements; they do NOT introduce new requirements.

</spec_lock>

<decisions>
## Implementation Decisions

### Editor Layout (Area 1)

- **D-01 (Portion row position):** Two numeric inputs labeled `Prepared (g)` and `You ate (g)` sit at the TOP of `MealIngredientEditForm`, immediately under the `Total ___ kcal` line and above the ingredient list. When both fields are equal (or `consumed_g` is NULL), the row is hidden behind a small `✐ split portion (you ate part of this)` link/affordance — keeps simple non-portion meals clean. Clicking the link reveals the two inputs.
- **D-02 (Ingredient kcal display):** Each ingredient row shows the **recipe (prepared) kcal** — the full-bowl value, not the scaled value. Editing a row's kcal edits the recipe value. The `Total` label changes to `Total (250g of 506g)  363 kcal` when consumed ≠ prepared, with the scaled sum as the displayed total. The total reads `Total  265 kcal` (no parenthetical) when the row is hidden.
- **D-03 (No-portion default render):** For meals where `consumed_g` is NULL or equal to `prepared_total_g`, hide the portion row and show only the `✐ split portion` affordance. Default state is "this is the full meal".
- **D-04 (Phase 1 invariant preserved):** The displayed `Total kcal` continues to satisfy `total = sum(scaled ingredient kcals)`. The scaling happens at display time when `consumed_g != prepared_total_g`; on save, the persisted ingredient rows store the SCALED kcal/macros (per SPEC requirement 5), so subsequent reads continue to satisfy `total = sum(ingredient.kcal)` without re-applying scaling.

### Extraction & Prompt Grammar (Area 2)

- **D-05 (Recognized portion phrases):** The `extraction_prompt` (`backend/app/ai/prompts.py:127–146`) is extended to recognize three portion forms:
  1. **`had Yg of [the/this] X`** when a composite was just described — strongest signal. Example: *"made salad with 200g paneer..., had 250g of this salad"* → `consumed_g=250`. The composition stays in `ingredients[]` at original prepared qtys.
  2. **`had a bowl/half/portion of X` / `had a third of X` / similar named fractions** — populate `consumed_g` when a numeric mapping is unambiguous (e.g., "half" → `consumed_g = 0.5 × prepared_total_g`, computed in enrichment). When the bowl/serving size cannot be inferred (e.g., "had a small bowl"), do NOT silently guess; let the meal be staged as low-quality (per D-07).
  3. **`ate Yg from a Zg [bowl/serving]`** — explicit two-number form. The LLM populates `consumed_g=Y`. **Note:** `Z` (the user-stated prepared total) is NOT preserved in the schema for v1; `prepared_total_g` always comes from ingredient sum. Document this as a known limitation for the planner — the editor lets the user override `prepared_total_g` after the fact.
- **D-06 (Ambiguity → low-quality gate):** When the prompt cannot decide whether a number is a portion or a single-ingredient qty (e.g., *"had 200g paneer salad"* with multiple ingredients implied but no explicit "of"), the meal flows through `is_low_quality_meal_extraction` and stages as a pending suggestion in the bell rather than auto-committing. User confirms in the bell. Reuses the existing low-quality path — no new mechanism.
- **D-07 (prepared_total_g source):** The LLM does NOT populate `prepared_total_g`. Always NULL from extraction. Enrichment computes `prepared_total_g = sum(ingredient.grams_equivalent)` after each ingredient resolves. If the resulting `prepared_total_g <= 0` and `consumed_g` is set, surface a `resolution_issue` and set `total_kcal=None` (per SPEC requirement 4 + the `fail-loud` memory).

### Claude's Discretion (Planner decides)

These were intentionally NOT discussed — the planner can resolve them from SPEC.md and the codebase:
- **Where scaling happens (server vs client).** SPEC requirement 5 mandates persisted ingredient rows hold scaled kcal/macros; that locks server-side scaling on confirm/PATCH. Display-time scaling on the client is also fine (D-04 requires it for unsaved edits).
- **Which PATCH endpoint accepts portion fields.** Editor uses `/fitness/meals/{id}` (`frontend/src/api/fitness.ts:79`). The generic `/api/nutrition/logs/{id}` likely also benefits but is lower priority. Planner picks the minimal surface.
- **Migration ordering / column types.** Two new nullable `Float` columns on `nutrition_logs` per SPEC requirement 1.
- **Test coverage layout.** Existing patterns in `backend/tests/` and `frontend/src/__tests__/` apply.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Locked Requirements
- `.planning/phases/04-portion-math/04-SPEC.md` — **Locked requirements — MUST read before planning.** 7 requirements + 9 acceptance checkboxes; this is the contract.

### Project-Level
- `.planning/REQUIREMENTS.md` — overall milestone requirements (EDIT-/FOOD-/AIEX- families completed in phases 1–3)
- `.planning/ROADMAP.md` — milestone roadmap (phases 1–3 complete; phase 4 added by this work)
- `.planning/STATE.md` — current milestone state
- `.planning/phases/01-ingredient-editor-ui/01-CONTEXT.md` — Phase 1 context with **design system tokens** (D-08), **Phase 1 invariant** (D-03: total_kcal = sum(ingredient.kcal)), and **editor wiring** (`MealIngredientEditForm` in `DayMealsList.tsx:302`)

### Backend Code Touched
- `backend/app/domains/nutrition/models.py` — `NutritionLog` model; needs two new nullable `Float` columns
- `backend/app/domains/nutrition/service.py:99` — `confirm_meal_with_ingredients` writes `parsed_data.ingredients[]` verbatim (currently)
- `backend/app/domains/nutrition/service.py:200` — `update_meal_ingredients` rebuilds ingredient rows on PATCH
- `backend/app/domains/nutrition/service.py:88` — `_recompute_totals` sums ingredient kcal/macros into log totals
- `backend/app/ai/schemas.py:37` — `ExtractedNutrition` Pydantic schema
- `backend/app/ai/prompts.py:127–146` — `extraction_prompt` ingredient grammar (where portion phrases get added)
- `backend/app/ai/enrich.py:45–151` — `enrich_meal_extractions` (the scaling step lives here)
- `backend/app/ai/extractors/meal.py` — `MealExtractor` (consumes the prompt)
- `backend/alembic/versions/` — migration directory; new revision needed
- `backend/tests/` — pattern lives here; SPEC requires unit test for scaling formula

### Frontend Code Touched
- `frontend/src/components/IngredientEditor.tsx` — pure ingredient list editor; D-04 says don't touch its core invariant. The portion row lives in the parent.
- `frontend/src/components/DayMealsList.tsx:302` — `MealIngredientEditForm` is where the portion row + reveal-on-link UI live (D-01, D-02, D-03)
- `frontend/src/api/fitness.ts:79` — `patchMeal` (PATCH `/fitness/meals/{id}`)
- `frontend/src/hooks/useFitnessMutations.ts:70` — `usePatchMeal` mutation
- `frontend/src/types/api.ts` — `MealIngredient`, `NutritionLogWithIngredients`, `PatchMealRequest` types; portion fields added here
- `frontend/src/__tests__/components/DayMealsList.test.tsx` — existing tests; ensure portion-row hide/reveal flows are covered

### Design System
- Phase 1's design tokens (Phase 1 CONTEXT.md D-08) are inherited verbatim. Numeric inputs use **Inter** for labels, **JetBrains Mono** for values per the typography table. Portion inputs visually mirror the existing `Time` / `Cheat meal` row styling.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `MealIngredientEditForm` (`DayMealsList.tsx:302`) is the right place for the portion row — it already manages ingredients state, time, cheat-meal, and submission via `usePatchMeal`. No new container needed.
- `IngredientEditor` is **child of** `MealIngredientEditForm`. Per D-04, do not modify its `total = sum(ingredient.kcal)` invariant. The portion row lives in the parent and computes the displayed total there.
- `is_low_quality_meal_extraction` (`backend/app/ai/enrich.py:15–42`) is the gate D-06 routes ambiguous portion meals through. No new gate needed; just expand the conditions or the prompt's behavior so ambiguous cases produce extractions that the existing gate flags.
- `_recompute_totals` (`backend/app/domains/nutrition/service.py:88`) operates on `MealIngredient` rows. Per SPEC requirement 5, ingredient rows are persisted with already-scaled values, so this function does not need to know about portion ratios — it sums the (already-scaled) values, which is exactly its current behavior.

### Established Patterns
- All DB queries scope by `user_id` (CLAUDE.md rule).
- All LLM calls go through `app/ai/llm.py` (CLAUDE.md rule); `MealExtractor` already complies.
- AI-generated rows start `pending_review` then become `confirmed` (CLAUDE.md). Portion-extracted rows that confirm cleanly auto-commit; ambiguous ones (D-06) flow through the existing low-quality → bell → suggestion path.
- Frontend components use Tailwind utilities + design tokens (no inline styles, no CSS files).

### Integration Points
- Migration: nullable columns; legacy rows read NULL → editor hides portion row (D-03) → behavior identical to today.
- Prompt change: append portion-phrase examples to the `meal:` block in `extraction_prompt` (`prompts.py:127–146`). Keep the existing kcal_user_declared / "Never fabricate" rules verbatim.
- Enrichment scaling: insert a `prepared_total_g = sum(grams_equivalent)` step at the end of the per-ingredient loop in `enrich.py:139` (just before the totals are summed). When `consumed_g` is set and `prepared_total_g > 0`, multiply each ingredient's kcal/macros by `consumed_g / prepared_total_g` BEFORE the `countable` sum. When `consumed_g` is set but `prepared_total_g <= 0`, surface `resolution_issue` and set `total_kcal=None`.
- Service path: extend `confirm_meal_with_ingredients` and `update_meal_ingredients` to read `prepared_total_g` / `consumed_g` from `parsed_data` / PATCH body, write them to the `NutritionLog`, and rely on enrichment-side scaling having produced already-scaled ingredient rows.

</code_context>

<specifics>
## Specific Ideas

### Falsifiable test for the prod-failure input
The SPEC's cardinal acceptance check is: *"I made salad with 200g paneer, 200g sweet corn, 100g brocolli and 6 sprays oil. Had 250g of this salad for dinner"* must yield `total_kcal` within ±10% of ~363 kcal. Hand-computed truth (using kcal_per_100g of paneer ≈ 265, sweet corn ≈ 86, broccoli ≈ 34, oil 6 sprays ≈ 27 kcal) gives a prepared sum ≈ 727 kcal across ~506g, scaled to 250g ≈ 359 kcal. Acceptable range: ~323–395 kcal. The previous-bug value (~726 kcal) must fall outside this range.

### Bell flow for ambiguous portions
When the LLM cannot decide between portion-of-composite and single-ingredient (D-06), the meal flows through `is_low_quality_meal_extraction` (already in place). No new flow needed. The bell already shows pending meal suggestions for user confirmation.

### Editor "split portion" affordance copy
The reveal link copy in D-03 is `✐ split portion (you ate part of this)`. The pencil glyph + parenthetical hint matches Jarvis's existing pattern of low-emphasis affordances using `text-text-muted` / `text-text-dim` color tokens.

</specifics>

<deferred>
## Deferred Ideas

### Saved-meals registry + recall
Decision in SPEC: the explicit save-as-named-dish checkbox, the per-user saved-meal registry, and "yesterday's X" / "leftover X" reference resolution are an entirely separate phase. When the user is ready, run `/gsd:spec-phase 5` to lock that scope. Notes carried forward from this session's spec interview:
- Save trigger = checkbox on meal log (no library page in v1)
- Recall = LLM-driven match against today + yesterday meals OR named/saved dishes; **strict literal-day filter** for "yesterday" (date-1, not "recent")
- Match confidence: auto-log only when LLM returns high confidence; medium/low → bell
- Saved meal stores ingredient list + a snapshot kcal/100g (food-like) so existing FoodLookup can resolve it; editor still surfaces ingredients for transparency

### User-stated bowl size in extraction (`Z` from "ate Yg from a Zg bowl")
v1 drops `Z` because enrichment computes `prepared_total_g` from ingredient sum. If users frequently want to override (cooking loss, water added, etc.), a future phase can add an LLM-extracted `prepared_total_g` field that the enrichment step uses when set, falling back to ingredient sum otherwise. Today, the user can edit `prepared_total_g` post-hoc in the calorie editor.

### AI auto-suggest "save this as a dish?"
Detecting repeated ingredient combos and proactively offering to save as a named dish — explicitly excluded from this milestone (and from the saved-meals follow-on phase). A future enhancement.

### Mid-meal updates via journal grammar
"Actually had 300g, not 250" as a follow-up message updating an existing meal log. v1 routes corrections through the calorie editor only.

### Multi-portion / split logging
"Ate 250g for lunch and 200g for dinner from the same bowl" — a single meal log per input is the v1 contract. Multi-portion logging is a separate phase if it's ever needed.

### Backfill of historical logs with portion data
New columns nullable, no retroactive split. Legacy rows read as 100% portion (D-03 default).

</deferred>

---

*Phase: 04-portion-math*
*Context gathered: 2026-05-20*
*Next step: /gsd:plan-phase 4 — research-backed plan for migration, prompt update, enrichment scaling, editor UI, and PATCH wiring.*
