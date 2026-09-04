# Direct-calorie capture

**Date:** 2026-05-18
**Status:** Design

## Problem

Users sometimes know the calorie count of a food or workout but don't want to (or can't) describe it well enough for the USDA-lookup or MET-computation pipeline to land on the right number. Examples:

- *"Had 300 cal chips"* — the user knows the bag's kcal; the lookup of "chips" is unreliable and qty/unit are unspecified.
- *"Burnt 250 cal in yoga"* — yoga's MET varies wildly (1.5–4.0); the user already saw the number on a watch.

Today, both inputs flow through the standard extraction → enrichment pipeline, which discards or misreports the user's number. The user has to fight the system to log what they already know.

## Goal

Allow any capture surface (Telegram, Fitness page capture box, Today journal) to accept user-declared calorie values and treat them as authoritative. Macros are best-effort: if the food name resolves in USDA, back-scale macros from the per-100g ratio; otherwise leave them null.

## Non-goals

- No new endpoints or DB columns. Reuse `nutrition_logs.total_kcal` and `physical_fitness_logs.calories_burned`.
- No UI work in this phase. PendingMealCard and journal pills will render the user-declared number through existing kcal display paths.
- No regex pre-extraction shortcut. Phrasing variants flow through the LLM.

## Approach

A single feature flowing through the existing extraction pipeline, with two narrow extension points:

1. **Schema** — add `kcal_user_declared` to `IngredientExtraction`. Add `calories_burned_user_declared` to workout `parsed_data` (free dict — no pydantic field).
2. **Prompt** — teach `extraction_prompt` and `reparse_prompt` to recognize "N cal/kcal/calories" tokens and emit them in the right field.
3. **Enrichment** — when an ingredient has `kcal_user_declared`, use it as the authoritative kcal for that ingredient; back-scale macros from USDA per-100g if a food match exists, else null macros.
4. **Workout materializer** — when `calories_burned_user_declared` is set, skip `estimate_calories()`; set `calorie_source = "user_declared"`, `met_value = None`.
5. **Auto-commit gate** — `is_low_quality_meal_extraction` already passes for user-declared meals because `total_kcal > 0`. No new bypass.

## Schema changes

`backend/app/ai/schemas.py`:

```python
class IngredientExtraction(BaseModel):
    raw_text: str
    name: str
    qty: float
    unit: str
    food_hint: str | None = None
    kcal_user_declared: float | None = None  # NEW
```

Workout `parsed_data` gains an optional key `calories_burned_user_declared: float | None`. No model class change — workout parsed_data is already a free dict throughout the pipeline.

No DB migration. `nutrition_logs.total_kcal` and `physical_fitness_logs.calories_burned` are already nullable. `physical_fitness_logs.calorie_source` is `String(20)` and accepts free strings — adding `"user_declared"` does not require a migration.

## Prompt changes

`backend/app/ai/prompts.py` — `extraction_prompt`, in the meal ingredient rules:

```
- If the user states explicit calories for an ingredient ("300 cal chips",
  "had a 250 kcal protein bar", "ate 400 calories of pasta"), set
  kcal_user_declared to that number. The user's stated value is the
  authoritative kcal for that ingredient — do not fabricate qty/unit to
  match. If qty/unit are not stated, use qty=1, unit="serving".
  Examples:
  - "Had 300 cal chips" → ingredients=[{name:"chips", qty:1,
    unit:"serving", kcal_user_declared:300}]
  - "Ate 200 cal almonds and 150 cal yogurt" → 2 ingredients, each with
    its own kcal_user_declared.
```

In the workout schema line:

```
- workout: {log_type, exercise_name, duration_minutes, value, unit,
  is_pr, calories_burned_user_declared, notes}
  When the user states explicit calories burned ("burnt 250 cal in
  yoga", "ran 30 min, burned 400 calories"), set
  calories_burned_user_declared to that number. Still capture
  duration_minutes if stated. exercise_name is REQUIRED — if the user
  only says "burnt 250 cal" with no activity, omit the workout entirely.
```

`reparse_prompt` gets the same two additions so corrections in the bell preserve user-declared kcal.

## Enrichment

`backend/app/ai/enrich.py` — inside the per-ingredient loop in `enrich_meal_extractions`, branch on `kcal_user_declared`:

```python
user_kcal = ing.get("kcal_user_declared")

if user_kcal is not None:
    kcal = float(user_kcal)
    if food and food.kcal_per_100g and food.kcal_per_100g > 0:
        ratio = kcal / food.kcal_per_100g
        protein = (food.protein_g_per_100g or 0) * ratio
        carbs = (food.carbs_g_per_100g or 0) * ratio
        fat = (food.fat_g_per_100g or 0) * ratio
        fiber_value = (food.fiber_g_per_100g or 0) * ratio if food.fiber_g_per_100g else None
        grams = round(ratio * 100, 1)
    else:
        protein = carbs = fat = 0
        fiber_value = None
        grams = 0
    issues.append(f"{ing['name']}: using user-declared {kcal:.0f} kcal")
else:
    # existing path: grams → factor → kcal/macros from per-100g
    ...
```

The `countable` filter (`source != "unresolved" and kcal != 0`) already keeps user-declared rows, so `total_kcal` sums correctly even when the food was unresolved.

The enriched ingredient record gains a `kcal_source` field: `"user_declared"` when `kcal_user_declared` was used, `"computed"` otherwise. The field is plumbed through enrichment for future UI surfaces; no UI work in this phase.

### Why the math works

`ratio = user_kcal / kcal_per_100g` is the inverse of the existing `factor = grams / 100`. Both express "how many 100g-equivalents of this food did the user consume", just from different starting facts. Reusing the same per-100g macro columns means we add a different way to compute the same factor, not a new code path.

## Workout materializer

`backend/app/domains/suggestions/service.py` — `_materialize_fitness`:

```python
async def _materialize_fitness(db, user_id, suggestion):
    parsed = suggestion.parsed_data
    record = PhysicalFitnessLog(
        user_id=user_id,
        source_id=suggestion.input_source_id,
        date=date.today(),
        log_type=parsed.get("log_type", "workout"),
        exercise_name=parsed.get("exercise_name"),
        duration_minutes=parsed.get("duration_minutes"),
        value=parsed.get("value"),
        unit=parsed.get("unit"),
        is_milestone=parsed.get("is_milestone", False),
        notes=parsed.get("notes"),
        status="confirmed",
    )

    user_kcal = parsed.get("calories_burned_user_declared")
    if user_kcal is not None:
        record.calories_burned = float(user_kcal)
        record.met_value = None
        record.calorie_source = "user_declared"
    else:
        cals, meta = await estimate_calories(db, user_id, record)
        record.calories_burned = cals
        record.met_value = meta.get("met")
        record.calorie_source = meta.get("source")

    db.add(record)
    return record
```

`backend/app/domains/fitness/capture.py` — `preview_calories_from_parsed` short-circuits at the top:

```python
if parsed_data.get("calories_burned_user_declared") is not None:
    out = dict(parsed_data)
    out["calories_burned"] = float(parsed_data["calories_burned_user_declared"])
    out["met_value"] = None
    out["calorie_source"] = "user_declared"
    return out
```

`met_value = None` is deliberate: MET is a property of activity intensity, and the user's kcal number does not carry that signal. Leaving MET null prevents downstream charts (e.g., the deficit chart in `tdee.py`) from treating user-declared workouts as MET observations that pollute future estimates.

## Auto-commit + surface behavior

`is_low_quality_meal_extraction` does not change. Its three gates all pass for user-declared meals:

- Gate 1 (meal_type missing): satisfied by the prompt's existing time-of-day inference.
- Gate 2 (empty ingredients): satisfied — one `IngredientExtraction` per declared item.
- Gate 3 (`total_kcal` is 0/None after enrichment): satisfied — user-declared kcal flows into `total_kcal` via the existing sum line.

All three surfaces (Telegram, Fitness page capture box, Today journal) call the same `ExtractionEngine.run()` → enrich → suggestion-create pipeline. They pick up user-declared kcal automatically once the prompt and enrichment changes land. No surface-specific code.

## Testing

New tests:

- `backend/tests/ai/test_enrich.py`
  - `test_user_declared_kcal_with_food_match_back_scales_macros` — "300 cal chips" + USDA chips entry → kcal=300, macros scaled from per-100g ratio.
  - `test_user_declared_kcal_with_no_food_match_uses_kcal_only` — unknown food → kcal=300, macros=0.
  - `test_compound_user_declared_kcal_sums_total` — "300 cal chips and 200 cal soda" → total_kcal=500.

- `backend/tests/domains/suggestions/test_materialize.py`
  - `test_materialize_workout_with_user_declared_kcal_skips_met` — parsed has `calories_burned_user_declared=250`, no duration → record kcal=250, met=None, source="user_declared".
  - `test_materialize_workout_falls_back_to_met_when_no_user_kcal` — existing path unchanged (regression guard).

- `backend/tests/domains/fitness/test_capture.py`
  - `test_preview_calories_short_circuits_on_user_declared` — preview returns 250 without touching MET table.

- Prompt-snapshot test (extending existing extraction tests):
  - "Had 300 cal chips" emits `kcal_user_declared=300`.
  - "Burnt 250 cal" with no activity emits no workout item.
  - "Burnt 250 cal in yoga" emits workout with `calories_burned_user_declared=250`, `exercise_name="yoga"`.

## Out of scope

- UI badge differentiating user-declared vs computed kcal on PendingMealCard / journal pills. The `kcal_source` field is plumbed through enrichment for future use.
- Direct-calorie water entries. Water is a separate `water_ml` field with its own contract.
- Editing kcal after the fact through a UI control. Existing edit paths still work; this design only changes the capture path.
