# Workout Calorie Estimation — Design

**Date:** 2026-05-16
**Domain:** `fitness`
**Status:** Approved, awaiting implementation plan

## Goal

When a workout is logged (manually or via AI extraction), estimate calories burned and store the estimate alongside the workout. Display the estimate as a chip on the workout card in the frontend.

## Non-goals

- BMR / resting calorie computation (Harris–Benedict, Mifflin–St Jeor) — deferred. v1 only counts *workout* calories.
- HR-based estimation (no wearable integration in this milestone).
- Recomputing historical estimates when profile changes — estimates are frozen at log time.
- Use of `User.height_cm`, `User.date_of_birth`, `User.gender` in v1 — stored but unused by the MET formula. Documented honestly to avoid overpromising.

## Method

Standard activity-based formula:

```
calories = MET × weight_kg × (duration_minutes / 60)
```

Where `MET` ("metabolic equivalent of task") is an activity-specific multiplier sourced from the Compendium of Physical Activities (e.g., walking ≈ 3.5, running 6 mph ≈ 9.8, weightlifting general ≈ 3.5, cycling moderate ≈ 6.8, yoga ≈ 2.5, swimming ≈ 6.0).

If duration is unknown, calories are not estimated (NULL). If weight is unknown (no `WeightLog` ever recorded), calories are not estimated (NULL).

## Architecture

### New module: `backend/app/domains/fitness/calories.py`

Single public entry point:

```python
async def estimate_calories(
    db: AsyncSession,
    user_id: str,
    log: PhysicalFitnessLog,
) -> tuple[float | None, dict]:
    """
    Returns (calories_burned, metadata).

    metadata always contains:
      - "met": float | None — the MET used (or None if unresolved)
      - "source": "table" | "ai_cached" | "ai_fallback" | None
      - "reason": str — present only when calories is None
                  ("no_duration", "no_weight", "no_met")
    """
```

Both write paths call this function. No raw calorie math anywhere else.

### Data model changes

#### `physical_fitness_logs` — add three columns

| Column | Type | Notes |
|---|---|---|
| `calories_burned` | `Float | None` | kcal, rounded to 1 decimal |
| `met_value` | `Float | None` | the multiplier used (frozen at log time) |
| `calorie_source` | `String(20) | None` | `"table"`, `"ai_cached"`, `"ai_fallback"`, or `None` |

#### `physical_fitness_logs` — drop `body_weight_kg`

Removed entirely. `WeightLog` is the canonical weight source. Migration drops the column. AI extraction prompt updated so weight mentions in fitness context emit a `weight_log` extraction instead of populating a workout column.

#### New table: `exercise_met_values`

The MET lookup + learning cache.

| Column | Type | Notes |
|---|---|---|
| `id` | `String(36)` PK | uuid |
| `exercise_key` | `String(255)` UNIQUE NOT NULL | normalized: `name.strip().lower()` |
| `met` | `Float` NOT NULL | the MET value |
| `source` | `String(20)` NOT NULL | `"seed"` or `"ai"` |
| `created_at` / `updated_at` | `DateTime` | standard |

Seeded on first migration with ~30 common exercises. AI fallbacks insert with `source="ai"` so subsequent identical workouts hit the table.

### Weight resolution helper

New helper in `weight_service`:

```python
async def get_current_weight_kg(db: AsyncSession, user_id: str) -> float | None:
    """Most recent WeightLog.weight_kg for the user, ordered by date desc, created_at desc.
    Returns None if no WeightLog exists."""
```

Single source of truth for "what does this user weigh right now." `estimate_calories` calls this. Reused by any future feature that needs current weight.

## Calculation flow

`estimate_calories` runs these steps in order:

1. **Duration check.** If `log.duration_minutes` is `None` or `<= 0`, return `(None, {"reason": "no_duration", "met": None, "source": None})`.
2. **Resolve weight.** Call `weight_service.get_current_weight_kg(db, user_id)`. If `None`, return `(None, {"reason": "no_weight", "met": None, "source": None})`.
3. **Resolve MET.**
   1. Normalize: `key = log.exercise_name.strip().lower()` (or `log_type` if `exercise_name` is None).
   2. Lookup `exercise_met_values` by `exercise_key`. If hit, use it. `source = "table"` if the row's `source == "seed"`, else `"ai_cached"`.
   3. Miss → call `app.ai.llm` with a tight prompt: *"Return only a single decimal number representing the MET value for this exercise: {name}"*. Validate response parses to a float in `[0.5, 20.0]`. On success, insert into `exercise_met_values` with `source="ai"` and use it. `source = "ai_fallback"` for this log.
   4. AI fails or returns garbage → log a warning, return `(None, {"reason": "no_met", "met": None, "source": None})`. **No silent default.**
4. **Compute.** `calories = round(met * weight_kg * (duration_minutes / 60), 1)`. Return `(calories, {"met": met, "source": source})`.

### AI MET fallback audit

Every AI fallback writes an entry to `ai_audit_logs` with action type `met_lookup`, the exercise name, the returned MET, and the resulting calorie value. Per the project rule that every AI action is audited.

## Integration points

### `fitness/service.py`

- `create_fitness_log` — after constructing the model and before `db.flush()`, call `estimate_calories` and populate `calories_burned`, `met_value`, `calorie_source`.
- `update_fitness_log` — recompute **only if** `duration_minutes` or `exercise_name` changed in the update payload. Otherwise leave the existing values frozen.

### `suggestions/service.py`

- `_materialize_fitness` — same call before `db.add(record)`.

### `fitness/schemas.py`

- Response schema gains `calories_burned`, `met_value`, `calorie_source`.
- Request schemas do **not** accept these fields — they're computed.
- Remove `body_weight_kg` from all three schema classes.

### `ai/schemas.py`

- Remove `body_weight_kg` from `ExtractedFitness`.

### `ai/prompts.py`

- Update extraction guidance: weight mentions go to `weight_logs`, not workout fields.

### `frontend`

- New chip on the workout card: 🔥 + `calories_burned` + ` kcal`. Only renders when `calories_burned` is not null.
- Tooltip on hover: `"~{calories} kcal · {met} MET × {duration} min ({source})"` so the user can sanity-check. (Weight is intentionally omitted from the tooltip — we don't store the weight used at log time, and showing the *current* weight would risk implying it was used.)
- Remove the `body_weight_kg` label from `BellCard.tsx`'s label map.

## Testing

### Backend unit tests (`tests/domains/test_fitness_calories.py`)

- Happy path: known exercise (table hit) + duration + recent WeightLog → correct calories.
- AI cache hit: pre-populate `exercise_met_values` with `source="ai"` → returns with `calorie_source="ai_cached"`.
- AI fallback miss: mock LLM to return `"7.0"`, verify row inserted with `source="ai"`, returned `calorie_source="ai_fallback"`.
- AI fallback failure: mock LLM to raise / return `"banana"` → returns `(None, {"reason": "no_met"})`, no row inserted.
- No duration → `(None, {"reason": "no_duration"})`.
- No WeightLog → `(None, {"reason": "no_weight"})`.
- Normalization: `"Running"`, `" running "`, `"running"` all hit the same key.

### Backend service tests

- `create_fitness_log` populates the three new columns.
- `update_fitness_log` recomputes when `duration_minutes` changes.
- `update_fitness_log` recomputes when `exercise_name` changes.
- `update_fitness_log` does **not** recompute when only `notes` or `status` changes (existing values preserved).

### Backend integration test

- Suggestion materialization path: AI-extracted workout receives calorie estimate.

### Frontend tests

- Chip renders when `calories_burned` is present.
- Chip hidden when `calories_burned` is null.
- Tooltip shows the math.

### Migration

- Migration test: existing rows have `body_weight_kg` data preserved → migration reads it before drop, optionally writing a one-time backfill into `weight_logs` for any user/date pair that doesn't already have a WeightLog. (See "Migration backfill" below.)

## Migration

Single Alembic revision:

1. Create `exercise_met_values` table.
2. Seed ~30 rows (running, walking variants, cycling variants, weightlifting, yoga, swimming, hiking, rowing, elliptical, jump rope, bodyweight circuit, etc.).
3. Add `calories_burned`, `met_value`, `calorie_source` columns to `physical_fitness_logs`.
4. **Backfill from `body_weight_kg`** — for each row in `physical_fitness_logs` where `body_weight_kg IS NOT NULL` and no `WeightLog` exists for that `(user_id, date)`, insert a `WeightLog` row. Don't overwrite existing logs.
5. Drop `body_weight_kg` column from `physical_fitness_logs`.

Backfilling calories for existing rows is **not** included — historical workouts retain `calories_burned = NULL` and the chip simply doesn't render. This keeps the migration small and avoids surprise numbers appearing on old data.

## Seed list (initial `exercise_met_values`)

Approximate values, source: 2011 Compendium of Physical Activities. Final list refined during implementation.

| exercise_key | met |
|---|---|
| running | 9.8 |
| walking | 3.5 |
| brisk walking | 4.3 |
| cycling | 6.8 |
| weightlifting | 3.5 |
| strength training | 5.0 |
| yoga | 2.5 |
| swimming | 6.0 |
| hiking | 6.0 |
| rowing | 7.0 |
| elliptical | 5.0 |
| jump rope | 11.0 |
| pushups | 3.8 |
| pullups | 8.0 |
| sit-ups | 4.5 |
| squats | 5.0 |
| burpees | 8.0 |
| treadmill | 6.0 |
| stationary bike | 6.8 |
| stairmaster | 9.0 |
| pilates | 3.0 |
| crossfit | 8.0 |
| hiit | 8.0 |
| basketball | 6.5 |
| soccer | 7.0 |
| tennis | 7.3 |
| badminton | 5.5 |
| dancing | 4.8 |
| boxing | 7.8 |
| stretching | 2.3 |

## Open implementation questions (deferred to plan)

- Exact AI prompt wording and model choice for MET fallback.
- Whether the AI fallback runs synchronously inside `create_fitness_log` (blocks the request) or async (workout saves immediately, calories appear on next read). Default for v1: **synchronous** — keeps the create→display contract simple. Revisit if latency becomes a UX issue.
- Frontend chip styling — match existing card meta-row design (small, secondary text color, icon prefix).

## Out of scope

- Any v2 feature (HR data, BMR, recompute on profile change, time-decay of weight, sex/age-adjusted formulas) is explicitly out of scope.
- No changes to the weight tracking UI.
- No changes to the dashboard aggregations beyond what naturally surfaces with the new column (the dashboard service can sum `calories_burned` if useful, but is not a required deliverable here).
