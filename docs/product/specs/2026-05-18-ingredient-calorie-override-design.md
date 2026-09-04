# Ingredient Calorie Override

**Status**: Design
**Date**: 2026-05-18

## Problem

When a meal is logged via Telegram or the capture box, the LLM/USDA pipeline picks
per-100g macros for each ingredient and computes per-row kcal from
`grams_equivalent`. The numbers are often close but sometimes wrong — the user
knows that 100ml of cow milk is ~42 kcal in their carton, but the LLM returned 67.
Today the kcal cell in `IngredientEditor` is read-only, so the user has no way to
correct it. Worse, even if they could correct it for one meal, the next time they
log "cow milk" the same wrong value comes back.

Two distinct corrections are needed:

1. **Per-meal correction** — fix this meal's row without affecting future meals.
2. **Persistent correction** — teach Jarvis "this is what cow milk's kcal looks like
   in my world" so future LLM extractions resolve to the user's value.

## Goals

- Inline kcal edit on every ingredient row (per-meal correction).
- Optional "save as my food" path that persists the row's macros into the user's
  personal food list, so future LLM extractions resolve to the user's values.
- No regressions to the LLM/USDA extraction pipeline — overrides take effect
  through the existing local-first lookup ordering.

## Non-goals

- Bulk-editing a personal food library from a settings page (out of scope; the
  data model already supports it, but no UI for browsing/editing user foods).
- Sharing user-corrected foods between users.
- Per-meal macro overrides without also exposing the persistent path (the panel
  always offers both).

## Existing infrastructure

The data model is already half-built for this feature:

- `food_items.created_by` is a user FK; `source = "user"` distinguishes user-corrected
  entries from `seed | usda | llm`.
- `meal_ingredients.user_edited` is already a boolean and is set today by manual
  text edits in `IngredientEditor`.
- `app/ai/food_lookup.py::_local_lookup` already orders by
  `desc(created_by == user_id)`, so user-scoped FoodItems are preferred when
  resolving a name.
- `app/domains/foods/service.py::upsert_user_correction` already implements the
  insert/update logic for a user-corrected FoodItem.

What is missing:

- A router endpoint that exposes `upsert_user_correction`.
- UI affordances on the ingredient row for editing kcal inline and opening a
  details panel that includes a "save as my food" toggle.
- A visual indication on rows whose ingredient is already resolved against a
  user-created FoodItem.

## UI design

### Row layout (default state)

The current 12-column grid in `IngredientEditor.tsx` is replaced with a 4-cell
layout:

```
[ name input ]  [ amount input ]  [ kcal input | source tag | Edit btn ]  [ × ]
```

- **kcal input** — number input, blur-commits, sets `user_edited: true`. Two
  decimals max. Negative values rejected.
- **source tag** — small chip:
  - `★ my food` (warm/yellow) when `source === "user"` AND `food_item_id` is set.
  - existing source label (`llm`, `usda`, `seed`) otherwise.
- **Edit button** — text "Edit", opens the inline details panel below this row.

### Details panel (expanded state)

Clicking **Edit** expands an inline panel directly below the row (not a modal).
The panel contains:

```
Protein g  [____]   Carbs g  [____]   Fat g  [____]   Fiber g  [____]

[ ] Save these values as my "<food name>" — used for future logs

                                              [ Cancel ]  [ Save ]
```

- The four macro inputs are pre-populated from the row's current values. Empty
  string is treated as null on save (clears the value).
- The save-as-my-food checkbox is **unchecked by default**. Its label uses the
  ingredient's current `name`.
- The checkbox is **disabled with a tooltip** "Need a gram equivalent to save"
  when `row.grams_equivalent` is null or 0. (We can't derive per-100g without
  knowing the row's gram weight.)
- **Save** commits the panel's edits to the row (via `onChange`) and, if the
  checkbox is on, also POSTs to the user-correction endpoint.
- **Cancel** discards the panel's edits and collapses back to the row.

Only one row can have its panel expanded at a time. Opening another row's panel
collapses the current one (without saving).

### Visual feedback after save-as-my-food

A toast appears in the bottom-right: `Saved cow milk · 42 kcal/100ml`. The unit
is `100ml` if the row's unit is volumetric (ml, l, cup, tbsp, tsp), otherwise
`100g`. (Display only — the stored value is always `kcal_per_100g`, since
`food_items.kcal_per_100g` is the canonical column. Density is assumed 1g/ml
for simple liquids; for the corner case of "cup" or "tbsp" we use the row's
existing `grams_equivalent` to derive the per-100 value, which is correct
regardless of the displayed unit.)

After save, if the row's `food_item_id` was previously null, it is updated to
the saved FoodItem's id (so the row's source tag flips to `★ my food`
immediately).

## Backend design

### New endpoint

`POST /api/fitness/foods/user-correction`

```jsonc
// Request
{
  "name": "cow milk",
  "kcal_per_100g": 42,
  "protein_g_per_100g": 3.4,
  "carbs_g_per_100g": 5.0,
  "fat_g_per_100g": 1.0,
  "fiber_g_per_100g": 0
}
```

```jsonc
// Response (FoodItemResponse)
{
  "id": "uuid",
  "name": "cow milk",
  "kcal_per_100g": 42,
  "protein_g_per_100g": 3.4,
  "carbs_g_per_100g": 5.0,
  "fat_g_per_100g": 1.0,
  "fiber_g_per_100g": 0,
  "source": "user",
  "confidence": "high"
}
```

The endpoint:

1. Authenticates via `get_current_user`.
2. Validates `name` is non-empty and `kcal_per_100g` is `>= 0`.
3. Calls existing `upsert_user_correction(db, user_id, name, ...)`.
4. Returns the saved `FoodItem` as `FoodItemResponse`.

The macro fields are optional in the request (Pydantic `float | None = None`).
This is consistent with `food_items` allowing nulls for protein/carbs/fat/fiber
columns.

### No changes needed to lookup

`food_lookup._local_lookup` already orders results to prefer user-created
entries. Once a user FoodItem exists, the next LLM extraction for the same
normalized name will resolve to it before hitting USDA or the LLM fallback.

### Idempotency

`upsert_user_correction` is keyed on `(user_id, name_normalized)`. Re-saving
the same food name updates the existing row. No duplicate FoodItems are created
even if the user clicks save-as-my-food repeatedly.

## Frontend design

### Component structure

`IngredientEditor.tsx` already owns row state. It gains:

- A `expandedRow: number | null` state for which row's panel is open.
- A new presentational sub-component `IngredientDetailsPanel` rendered when
  `expandedRow === i`. Receives the row, returns `{ rowPatch, saveAsMyFood }`
  via callbacks.
- A new API helper `saveUserFoodCorrection({ name, kcal_per_100g, ... })` in
  `frontend/src/api/foods.ts` (created if it doesn't exist; otherwise added to
  the existing module).

### Per-100g derivation

When the user submits the panel with save-as-my-food checked:

```ts
const factor = 100 / row.grams_equivalent;
const payload = {
  name: row.name,
  kcal_per_100g: row.kcal * factor,
  protein_g_per_100g: row.protein_g != null ? row.protein_g * factor : null,
  carbs_g_per_100g:   row.carbs_g   != null ? row.carbs_g   * factor : null,
  fat_g_per_100g:     row.fat_g     != null ? row.fat_g     * factor : null,
  fiber_g_per_100g:   row.fiber_g   != null ? row.fiber_g   * factor : null,
};
```

Values are taken from the panel's just-edited state, not the row's pre-edit
state. The row's `food_item_id` is set to the response's id after success.

### Error handling

- Network or 4xx/5xx response: toast `Could not save — try again`. Row edits
  still apply locally (panel save commits to onChange first, network call
  second; failures don't undo the meal-level edit).
- Save button is disabled while the request is in-flight.

## Data flow

```
User edits text → LLM extraction → FoodLookup → MealIngredient row
   (source: llm, food_item_id: null or llm-cached)

User clicks Edit → panel opens → user edits macros + ticks save-as-my-food → Save
   ↓
   onChange(rows with patch) — commits to meal state in parent
   ↓ (only if checkbox on)
   POST /api/fitness/foods/user-correction → FoodItem (source: user)
   ↓
   Row's food_item_id updates to response.id, source tag flips to "★ my food"

Next time user logs cow milk:
   FoodLookup._local_lookup finds user FoodItem first
   → row arrives with source: user, food_item_id: <user-food-id>
```

## Testing

### Backend

`backend/tests/domains/test_foods.py`:

- `POST /api/fitness/foods/user-correction` requires auth (401 without token).
- Inserts a new user FoodItem when none exists for `(user_id, name_normalized)`.
- Updates the existing FoodItem when one already exists for the same user+name.
- Does not affect FoodItems created by other users (scope check).
- Rejects negative `kcal_per_100g` (422).
- Returns the saved row including the generated id.

### Frontend

`frontend/src/__tests__/components/IngredientEditor.test.tsx`:

- Inline kcal blur fires `onChange` with the new kcal value and `user_edited: true`.
- Clicking **Edit** opens the panel; macro inputs are populated from the row.
- Saving the panel without the checkbox calls `onChange` only (no API call).
- Saving with the checkbox calls `saveUserFoodCorrection` with values scaled to
  per-100g from `grams_equivalent`.
- Save-as-my-food checkbox is disabled when `row.grams_equivalent` is null/0.
- After successful save-as-my-food, the row's `food_item_id` is updated and the
  source tag renders as `★ my food`.
- Cancel collapses the panel without firing `onChange`.

## Migration

None. The schema already supports user-scoped FoodItems and per-row macro
storage.

## Risks

- **Stale `grams_equivalent`**: if the LLM got the gram conversion wrong (e.g.
  "1 cup milk" → 200g instead of 240g), saving as a personal food persists a
  per-100g value derived from the wrong gram weight. The toast surfaces the
  derived per-100 value so the user can spot the error before logging the next
  meal. Mitigation only — no automatic correction.
- **Name normalization collisions**: `normalize("cow milk") == normalize("Cow Milk")`,
  which is desired. But `normalize("milk")` and `normalize("cow milk")` are
  different rows. Users who save "milk" and "cow milk" as separate corrections
  get two FoodItems, and only the matching name will resolve. Acceptable —
  consistent with how the rest of `food_lookup` already behaves.
