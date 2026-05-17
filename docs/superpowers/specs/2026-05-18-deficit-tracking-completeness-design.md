# Deficit Tracking Completeness

**Date:** 2026-05-18
**Status:** Design

## Problem

The current `deficit_chart` (backend/app/domains/fitness/charts.py:148-277) excludes a day from
the deficit summary only when the day has *zero* meals AND *zero* workouts. A day with even one
logged meal counts toward the totals.

This under-penalizes incomplete tracking. Logging only a 300-kcal breakfast on a day with a
2000-kcal target produces a fake ~1700-kcal "savings" because the user's untracked lunch and
dinner are silently treated as zero.

## Rule

A day counts toward the deficit summary only when **all three main meals** —
`breakfast`, `lunch`, `dinner` — are **either logged or explicitly skipped**.

`snack` and generic `meal` entries are bonus and never required. They still affect the
day's total kcal, but they don't gate the day's inclusion.

If even one of `{breakfast, lunch, dinner}` is missing (no log, no skip), the day is
treated like an empty day: excluded from `summary.total_kcal`, `summary.from_diet`,
`summary.from_workouts`, and rendered as a blank/greyed bar in the chart.

## Skip mechanism

A skip is just a `NutritionLog` row marked with a new `is_skipped` boolean column.

```
NutritionLog(
  user_id, date, meal_type='breakfast',
  description='Skipped',
  total_kcal=0,
  is_skipped=True,
  status='confirmed',
)
```

Why this shape:
- One source of truth for "what's tracked for this day": the existing `nutrition_logs` query
  already pulls them; the deficit code just checks `meal_type` presence by date.
- All other kcal/protein/etc. aggregates already sum nullable fields, so a skip's `0`
  values are inert.
- The frontend renders skipped rows differently using the boolean.

### Schema change

Add to `nutrition_logs`:
```
is_skipped: bool NOT NULL DEFAULT FALSE
```

Alembic migration (autogenerate fine; one column, default false).

### Service-level constraint

`nutrition_service.create_meal` already accepts a meal_type. We add a sibling
`create_skip(user_id, date, meal_type, source_id=None)` helper that:
- Rejects `meal_type` not in `{breakfast, lunch, dinner}` with HTTPException 400.
- Rejects if a non-skipped meal already exists for that `(user_id, date, meal_type)`
  — the user should delete the meal first. Skip-then-eat is fine: a logged meal can
  replace a skip (delete the skip, log the meal).
- At most one skip per `(user_id, date, meal_type)`. Idempotent: if a skip already
  exists, return it instead of erroring.
- Always writes `status='confirmed'` (no review queue for skips — they're trivial).

Deletion of a skip is just `DELETE /api/nutrition/logs/{id}` (existing endpoint;
skips are normal nutrition_logs).

## Backend changes

### `backend/app/domains/fitness/charts.py`

Replace the empty-day check in `deficit_chart`:

```python
MAIN_MEALS = {"breakfast", "lunch", "dinner"}

# Build a set of (date, meal_type) pairs from logged or skipped main meals.
tracked_main_by_date: dict[date_type, set[str]] = {}
for m in meals:
    if m.meal_type in MAIN_MEALS:
        tracked_main_by_date.setdefault(m.date, set()).add(m.meal_type)
# (skips are already in `meals` because the query has no is_skipped filter)

# Per day:
has_all_main_meals = MAIN_MEALS.issubset(tracked_main_by_date.get(cur, set()))
has_any_workout = cur in burn_by_date
is_empty_day = not has_all_main_meals and not has_any_workout
is_incomplete_day = not has_all_main_meals and has_any_workout
```

Behavior:
- `is_empty_day` (no main meals, no workout) — same as today: excluded, blank bar.
- `is_incomplete_day` (workout but missing meals) — also excluded from totals.
  Reasoning: per Q4, partial tracking is treated the same as empty for deficit
  summary purposes. We collapse both into a single `is_empty_day=True` flag in the
  response so the frontend has a single rendering path.
- A day with all 3 main meals tracked (logged or skipped) is included even if no
  workout — the existing NEAT bonus rules still apply.

The response shape stays the same. `is_empty_day` simply has a slightly broader
definition. No new fields.

### Eaten kcal

Skipped meals contribute `total_kcal=0`, so the existing `eaten_by_date` sum is
unchanged. No code change needed in the eaten calculation.

### Dashboard (`dashboard.py`)

`fitness_dashboard.kcal.deficit_today` is computed from the same `target - eaten`
math. We apply the same gate: if today is missing any of `{breakfast, lunch, dinner}`,
return `deficit_today: None`. The frontend already handles `None` as "no data yet"
(greyed-out card). `deficit_week_cum` re-uses `deficit_chart` indirectly — it follows
the same gate automatically because we read from the chart points.

`meals` block in dashboard payload includes `is_skipped` so the frontend can render
skipped rows.

## AI extraction

### `backend/app/ai/schemas.py`

Add a new top-level extraction type alongside `meal`:

```python
class MealSkipExtraction(BaseModel):
    type: Literal["meal_skip"] = "meal_skip"
    date: date | None = None     # nullable -> defaults to message date
    meal_type: Literal["breakfast", "lunch", "dinner"]
```

### `backend/app/ai/prompts.py`

Add a brief prompt section:

> If the user explicitly says they skipped a meal — e.g. "skipped breakfast",
> "no lunch today", "didn't eat dinner", "fasting until evening" — emit a
> `meal_skip` extraction with `meal_type` set to the affected main meal.
> Only `breakfast`, `lunch`, `dinner` are valid. "Fasting until dinner" implies
> skipping breakfast AND lunch — emit two separate extractions.
> "Light lunch" / "small breakfast" is NOT a skip — extract as a normal `meal`.

### Suggestion → commit path

`backend/app/domains/suggestions/service.py` learns a `meal_skip` branch that calls
`nutrition_service.create_skip(...)`. Telegram auto-commit (per
backend/app/domains/telegram/inbound.py) handles `meal_skip` the same way it handles
`meal` — auto-confirm.

### Quality gate

Skip extractions must have a non-null `meal_type` from the allowed set. If the LLM
emits a malformed skip (e.g. `meal_type=None`), drop it on the floor like other
low-quality extractions.

## Frontend

### Types (`frontend/src/types/api.ts`)

Add `is_skipped: boolean` to the `Meal` type. Add it to `DashboardMeal` and the
suggestion shapes that already mirror nutrition_logs.

### `DayMealsList` (`frontend/src/components/DayMealsList.tsx`)

For the selected date:
1. Render existing logged meals (skipped or not). Skipped rows show as
   "Breakfast — *skipped*" in muted color, with a small `×` (undo) button.
2. After the logged-meal rows, append "missing slot" rows for any of
   `{breakfast, lunch, dinner}` not present. Each row shows the meal-type label
   and two buttons: **+ Log** (opens the existing meal-add flow with meal_type
   pre-filled) and **Skip** (calls a new `POST /api/nutrition/skips` endpoint).

### Layout

```
TODAY'S MEALS                                   ← 17/05/2026 →
┌──────────────────────────────────────────────────────────┐
│ Pizza and Beer                                 1132.5 kcal│
├──────────────────────────────────────────────────────────┤
│ Mango                                              99 kcal│
├──────────────────────────────────────────────────────────┤
│ Breakfast — skipped                                    × │  (greyed)
├──────────────────────────────────────────────────────────┤
│ Dinner — not tracked              [+ Log]  [Skip]         │  (greyed)
└──────────────────────────────────────────────────────────┘
```

(The example above shows lunch logged as "Pizza and Beer", breakfast skipped, snack
"Mango" logged, dinner missing.)

### Skip undo

Tapping `×` on a skipped row deletes the underlying nutrition_log via the existing
`DELETE /api/nutrition/logs/{id}` endpoint, which is already wired up for meal
deletion (see the inline edit/delete work in commit 0024189). The day immediately
flips back to "Dinner — not tracked".

### `DeficitChart` and bell text

No structural change — `is_empty_day` rendering already handles "blank/greyed bar".
Tooltip on a partial day reads:
> "Incomplete tracking — log or skip breakfast/lunch/dinner to count this day."

`useDeficitSeries` and `buildDeficitSummary` already exclude empty days; no logic
change needed.

## API surface

New endpoint:

```
POST /api/nutrition/skips
  body: { date: ISO, meal_type: "breakfast" | "lunch" | "dinner" }
  -> 201 { id, date, meal_type, is_skipped: true, ... }
```

Existing endpoints unchanged. Skips are returned in `GET /api/nutrition/logs`
and the dashboard `meals` block alongside regular meals.

## Migration / rollout

- Existing nutrition_logs default to `is_skipped=False` (alembic default).
- Existing days that were "fully tracked" by the old definition (≥1 meal, no
  workout) but lack one of breakfast/lunch/dinner will now flip to `is_empty_day`
  and drop out of the deficit summary. **This is the intended behavior** — those
  days were the bug. We accept the visible historical change.
- No data backfill. Past days where the user skipped meals just won't count
  unless they retroactively log skips.

## Testing

Backend:
- `test_fitness_charts.py` — add cases:
  - day with breakfast+lunch only, no dinner → excluded
  - day with breakfast+lunch+dinner-skip → included (sums to target deficit)
  - day with three skips → included, eaten=0, target-sized savings
  - day with breakfast+workout, no lunch/dinner → excluded
- `test_nutrition.py` — add `create_skip` cases:
  - happy path
  - rejects `meal_type='snack'`
  - idempotent (second skip returns same row)
  - rejects when a logged breakfast already exists for that date
- `test_telegram.py` — extend with a `meal_skip` extraction round-trip.

Frontend:
- `DayMealsList.test.tsx` — renders missing slots, skip button, skipped rows.
- `useFitnessDashboard.test.tsx` — mocks deficit gating with new `is_empty_day`
  semantics.
- `Fitness.test.tsx` — clicking Skip POSTs and re-renders.

## Out of scope

- Surfacing "you're missing dinner — skip or log it?" as an active nudge. The
  greyed row is sufficient for now.
- Custom required-meal sets per user. Always breakfast/lunch/dinner.
- Marking a single nutrition_log as "this is the only meal I had today, count
  it" — users skip the others instead.
