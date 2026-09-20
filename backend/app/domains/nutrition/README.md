# Nutrition domain

Owns meal logs (`NutritionLog`) and their ingredients: what was eaten, its macros, portions, cheat flags, and explicit skips. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `NutritionLog` plus its relationship to `MealIngredient`.
- `schemas.py` — CRUD, skip, meal-with-ingredients, and patch models.
- `service.py` — log CRUD, skip creation, ingredient/total recompute, portion rescaling.
- `router.py` — HTTP surface: log CRUD at `/api/nutrition`, meal read/patch at `/api/fitness`.

## Model and invariants

- `NutritionLog.status` defaults to `pending_review`; extraction writes `confirmed`.
- `MAIN_MEAL_TYPES = {breakfast, lunch, dinner}` — the three tracked main meals.
- A skip is a confirmed `NutritionLog` with `is_skipped=True, total_kcal=0`; at most one per `(user, date, meal_type)` and idempotent. Skipping a meal type that already has a real meal raises (`ValueError` → 409) and an invalid meal type raises 400.
- `_recompute_totals` excludes unresolved ingredients with `kcal == 0`.
- Persisted `MealIngredient.kcal`/macros are **consumed-view (scaled)**; `grams_equivalent` stays recipe-view.
- Fail-loud: when `consumed_g` is set but `prepared_total_g` is None or ≤ 0, meal totals are nulled rather than summed.

## Endpoints

- `/api/nutrition`: `GET/POST /logs`, `GET/PATCH/DELETE /logs/{id}`, `POST /skips`.
- `/api/fitness` (legacy prefix, kept for wire compatibility): `GET /meals?date=`, `PATCH /meals/{id}`.

## Behavior and gotchas

- Every create/update/delete/skip/portion write emits `write_effect(EffectResource.fitness)` — nutrition has no Effect of its own.
- `update_meal_ingredients` has four cases: (A) replace ingredients verbatim, (B) replace + scale by `consumed_g / prepared_total_g`, (C) rescale only — un-scale existing rows by the old ratio then re-scale by the new, (D) both absent — no-op.
- `_ingredient_kwargs` coerces LLM-omitted NOT NULL fields (`raw_text`, `kcal`, `confidence`, `source`) to defaults rather than 500-ing.
- The meal PATCH route reads the missing portion field from the log so a partial body still forms a complete ratio.
- Nutrition is read by the fitness domain (dashboard, kcal/deficit charts, day dots) for calorie and deficit math.

## Frontend

- Meal UI lives on the Fitness page. `frontend/src/api/fitness.ts` (`getMeals`, `patchMeal`, `postNutritionSkip`, `patchNutritionLog`, `deleteNutritionLog`), `types/fitness.ts`.
- Components: `DayMealsList`, `PendingMealCard`, `IngredientEditor`, `IngredientDetailsPanel`, `DietChart`, `DeficitChart`; `lib/mealSections.ts`.
- Hook: `useMealsByDate`; widget: `CheatBudget`.
- View Component: `nutrition.log` (`NutritionLogView`).

## Tests

- `backend/tests/domains/test_nutrition.py`, `test_nutrition_meals.py`, `test_nutrition_portion_schema.py`, `test_nutrition_portion_service.py`, `test_meal_patch_portion.py`.
