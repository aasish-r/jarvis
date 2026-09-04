# Meals by Section — Design

## Problem

`DayMealsList` currently renders all of a day's meals as a flat list. Items show their `meal_name` (or `meal_type` as a fallback), with one row per `nutrition_logs` record. This makes it hard to scan a day's eating at a glance: a user can't tell which items were lunch versus snacks, and skipped/missing rows for the three mandatory meals (breakfast/lunch/dinner) are interleaved with logged items rather than anchored to their meal.

The deficit calculation already treats breakfast, lunch, and dinner as the three mandatory slots that must be either logged or skipped. The UI should reflect that structure.

## Goals

- Group a day's nutrition logs into four named sections: **Breakfast**, **Lunch**, **Dinner**, **Snack**.
- Always render all four sections in that fixed order, so the UI shape is predictable across days.
- Preserve the existing missing-slot/skip/undo affordances for the three mandatory meals.
- Show a per-section calorie subtotal in the section header.
- Keep the change purely presentational — no backend or schema changes.

## Non-goals

- No new entry points for adding meals. Capture continues through existing flows.
- No changes to how `MAIN_MEAL_TYPES` is defined or how the deficit gate works on the backend.
- No reordering of items within a section.
- No "Add snack" affordance — snacks aren't mandatory and don't get a Skip button.

## Layout

```
TODAY'S MEALS                              ←  18/05/2026  →
─────────────────────────────────────────────────────────────
BREAKFAST                                            324 kcal
  Milk                                               324 kcal

LUNCH                                                784 kcal
  kodo millet                                        476.6 kcal
  methi dal                                          307.5 kcal

DINNER                                            — not tracked  [Skip]

SNACK                                                806.6 kcal
  Kodo millet                                        476.6 kcal
  Curd                                               120 kcal
  Snack                                              210 kcal
```

If a mandatory meal has been explicitly skipped:

```
BREAKFAST                                              skipped
```

(with the existing `×` undo affordance, no subtotal)

If the Snack section is empty:

```
SNACK
  No snacks logged
```

(no subtotal, quiet caption)

## Behavior

### Bucketing

Client-side, in a pure helper:

- `meal_type === "breakfast"` → Breakfast section
- `meal_type === "lunch"` → Lunch section
- `meal_type === "dinner"` → Dinner section
- everything else (e.g. `snack`, the AI fallback `meal`, future custom types) → Snack section

The set of "main" meal types — `breakfast`, `lunch`, `dinner` — is the same set that the backend's `MAIN_MEAL_TYPES` enforces. The frontend already declares this locally as `MAIN_MEALS` in `DayMealsList.tsx`; the new helper reuses that constant.

### Within a section

Items render in API order (no resort). Each item uses the existing row JSX:
- A logged meal renders the existing collapsible row with ingredients, edit, delete.
- A skipped meal renders the existing `Breakfast — skipped` row with the undo `×`.
- A missing mandatory meal (no log at all) renders the existing `MissingMealSlot` with the Skip button.

### Section headers

- Always render all four section headers in fixed order: Breakfast, Lunch, Dinner, Snack.
- Each header shows a kcal subtotal on the right when there are non-skipped logged items in that section. Subtotal is the sum of `total_kcal` across non-skipped items; skipped items contribute nothing. If the only thing in the section is a skipped row, missing slot, or empty caption, no subtotal is shown.
- A subtotal of `0` is suppressed (treated as "nothing to total").

### Empty Snack section

When the Snack bucket is empty, the section renders its header followed by a quiet `No snacks logged` caption. No Skip button (snacks aren't mandatory).

### Empty day

When `meals=[]`:
- For today: B/L/D show "not tracked" with Skip; Snack shows the empty caption. The previous "Meals show up here." caption is no longer needed because the sections themselves communicate the empty state.
- For past dates: same — B/L/D show "not tracked" with Skip, Snack shows empty caption. The previous "No meals logged on …" caption is no longer needed.

The previous `formatEmptyDate` helper and `hasContent`/empty-caption branch can be removed.

## Component shape

Refactor `DayMealsList.tsx` internally:

1. **`bucketMealsBySection(meals: NutritionLogWithIngredients[])`** — pure function returning `{ breakfast, lunch, dinner, snack }` each as an array of meals in input order. Easy to unit test in isolation.

2. **`<MealSection>`** — new component taking:
   ```ts
   {
     label: "Breakfast" | "Lunch" | "Dinner" | "Snack";
     items: NutritionLogWithIngredients[];
     missingSlot?: { mealType: "breakfast" | "lunch" | "dinner"; date: string };
     emptyCaption?: string; // used by Snack when items=[]
     openId, setOpenId, editingId, setEditingId; // shared state passed down
   }
   ```
   Renders the header + items + missing-slot row (if provided) + empty caption (if provided and items empty).

3. **Subtotal helper** — `sectionSubtotalKcal(items)` sums `total_kcal` across non-skipped items, treating `null` kcal values as `0` (skip them in the sum). Returns `null` if sum is `0` or there are no non-skipped items, so the header suppresses the subtotal label.

4. **`DayMealsList`** — drives bucketing and renders the four `<MealSection>`s in order. Decides per-section whether to pass `missingSlot` (only when the bucket is empty AND the section is mandatory AND there's no skipped row for it).

The existing `MissingMealSlot`, `UndoSkipButton`, `MealEditForm`, `DeleteMealButton` components stay where they are and are reused by `<MealSection>` unchanged. Open/edit row state stays lifted in `DayMealsList` (single open-row at a time across the whole day, matching today's behavior).

## Edge cases

- **Skipped + missing for the same meal type:** the current data model places a single nutrition_logs row per (user, date, meal_type) when skipped. If a skipped row exists, that's what renders — no missing-slot row alongside it. The bucketing helper places the skipped row in its bucket like any other; the section just doesn't get a `missingSlot` prop.
- **Multiple logs for the same mandatory meal type:** the backend doesn't currently prevent duplicates for non-skip logs (only skip-creation enforces uniqueness). If a user has two `lunch` rows, both render in the Lunch section in API order; subtotal sums both. No special handling.
- **`meal_type === "meal"` (AI fallback):** lands in Snack. Acceptable today because the fallback is rare and the deficit gate uses the backend `MAIN_MEAL_TYPES` set, not the UI section.
- **Future meal types (e.g. `pre-workout`):** also land in Snack. If product later wants a fifth section, the bucketing helper is the only place to extend.

## Tests

New tests in `frontend/src/__tests__/components/DayMealsList.test.tsx`:

- **Bucketing** (against the helper directly): breakfast/lunch/dinner route to their sections; `snack`, `meal`, and an unknown `pre-workout` all route to Snack.
- **Sections render in fixed order:** queries the four section headers and asserts their DOM order, even when only some buckets have items.
- **Snack empty state:** with no snack-bucket items, header + `No snacks logged` caption render; no Skip button under Snack.
- **Subtotals:** Breakfast with two logged items shows summed kcal; section with only a skipped row shows no subtotal; section with all-`null` `total_kcal` items shows no subtotal; mixed null/non-null sums only the non-null values.
- **Skipped item placement:** a skipped breakfast renders inside the Breakfast section (not somewhere else), with the existing skipped-row text + undo button.
- **Missing slot placement:** with no breakfast log, Breakfast section shows the existing `Breakfast — not tracked` row with Skip button.
- **Existing behavior preserved:** the existing tests for "expands ingredients on click", "renders today's heading", "labels yesterday explicitly", and the skip-click flow continue to pass after the refactor (updated where the assertions are now scoped within a section).

The previous "shows empty caption only when no meals" test is dropped — that empty caption is removed from the design.

## Out of scope / follow-ups

- A future "Other" section for unrecognized meal types if the bucketing rule proves too lossy.
- Per-section macro subtotals (protein/carbs/fat). Today only kcal totals are surfaced because that's what the row displays.
- Drag-to-reorder within a section.
