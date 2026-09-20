# Foods domain

Owns the food catalogue (`FoodItem`), meal ingredients (`MealIngredient`), and per-user unit conversions used to resolve and price what a meal contains. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `FoodItem`, `MealIngredient`, `UnitConversion`.
- `schemas.py` — search, user-correction, and unit-conversion models.
- `service.py` — food search, user corrections, unit-conversion upsert/list.
- `router.py` — HTTP surface, mounted at `/api/fitness/foods`.

## Model and invariants

- `FoodItem.name_normalized` (lowercased, punctuation-stripped) is the lookup key; optional `created_by` marks user-owned rows.
- `FoodItem` stores macros per 100 g; `source` distinguishes seed/usda/llm/user and `confidence` is high/medium/low.
- `MealIngredient.nutrition_log_id` FKs to `nutrition_logs` with `ondelete="CASCADE"`; `food_item_id` is optional.
- `MealIngredient.kcal`/macros are consumed-view (scaled by the nutrition portion ratio) while `grams_equivalent` is recipe-view.
- `UnitConversion` is effectively unique per `(user_id, food_name_normalized, unit)`; `grams_per_unit = grams_total / qty`.
- Nutrition owns `MealIngredient` lifecycle; foods defines its table and the unit math.

## Endpoints (`/api/fitness/foods`)

- `GET /search?q=&limit=` — normalized substring search; the user's own foods rank first.
- `POST /user-correction` — upsert a user-owned `FoodItem`.
- `POST /unit-conversions`, `GET /unit-conversions?food_name=` — upsert and list conversions.

## Behavior and gotchas

- Food lookup is global, not user-scoped; only `created_by` ordering personalizes results.
- `upsert_user_correction` normalizes the name and overwrites macros on an existing user row.
- Writes emit `write_effect(EffectResource.fitness)` — foods has no Effect of its own.
- Search orders by `created_by == user_id` first, then `confidence` descending.
- The seed catalogue lives in the fitness domain (`fitness/seed_foods.py`).

## Frontend

- `frontend/src/api/foods.ts`, `hooks/useFoodsSearch.ts`, `components/IngredientEditor.tsx`.

## Tests

- `backend/tests/domains/test_food_items.py`, `test_unit_conversions.py`, `test_seed_foods_shape.py`.
