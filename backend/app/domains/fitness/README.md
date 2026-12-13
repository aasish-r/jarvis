# Fitness domain

Owns workout/activity logging, body-weight tracking, calorie and MET estimation, and the fitness dashboard, charts, and milestones. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `PhysicalFitnessLog` (a workout/activity log).
- `weight_models.py` — `WeightLog` (a confirmed weigh-in).
- `met_models.py` — `ExerciseMetValue` (a cached MET lookup).
- `schemas.py` — CRUD, weight, and capture request/response models.
- `service.py` — log CRUD over an `OwnerScopedResource`; calorie recompute; emits the `fitness` Effect.
- `calories.py` — `estimate_calories`, step-derived duration, `credited_activity_burn` (Health Connect aware).
- `weight_service.py` — weight validation/upsert, MA7, weekly downsample, current weight.
- `met_service.py` — table-first MET lookup with AI fallback and cache write.
- `met_seed.py` — seed MET values (2011 Compendium of Physical Activities).
- `capture.py` — fitness-page text capture: extraction, meal enrichment, suggestion staging.
- `charts.py` — weight / kcal / deficit / workout-heatmap read models.
- `dashboard.py` — `build_dashboard` day aggregation.
- `days.py` — ISO dates that have confirmed meals, workouts, or weigh-ins.
- `milestones.py` — unified PR-workout + `fitness_milestone` event feed.
- `seed_foods.py` — seed `food_items` data used as a migration source (exercised by tests).
- `router.py` — HTTP surface, mounted at `/api/fitness`.

## Model and invariants

- `PhysicalFitnessLog.status` defaults to `pending_review`; imported/confirmed rows carry other statuses.
- Unique `(source_kind, source_record_id)` (`uq_fitness_logs_source`) dedupes imported workouts.
- Logs with `source_kind == "health_connect"` cannot be edited or deleted via the API (409).
- `WeightLog` has one confirmed row per `(user_id, date)` — `upsert_weight` updates in place. `weight_kg` is bounded 20–300 by `validate_weight`.
- `ExerciseMetValue.exercise_key` is unique; `source` is `seed | ai`.
- Calorie estimates freeze at log time. Only `duration_minutes`, `exercise_name`, `log_type` (`RECOMPUTE_TRIGGERS`) trigger a recompute; an explicit `calories_burned` sets `calorie_source="user"` and is never clobbered. A log whose `calorie_source` is `user` or `user_declared` is also never re-estimated when a trigger field changes, unless the same PATCH sends `calories_burned`. (Suggestion materialization only creates logs, so it needs no such guard.)
- `estimate_calories` needs duration, a current weight, and a MET; otherwise it returns `None` with a `reason` (`no_duration` / `no_weight` / `no_met`). Steps-only logs derive duration at 100 spm.
- Activity burn credits Health Connect active calories (or steps × 0.04 kcal) plus Jarvis-only workouts; HC workouts are not double-counted.

## Endpoints (`/api/fitness`)

- `POST /logs`, `PATCH/DELETE /logs/{id}` — workout log create/edit/delete (the unbounded list and single read were removed as unused in #578); PATCH/DELETE reject HC imports.
- `GET /weight`, `/kcal`, `/deficit` — time-series charts; `window` is query-validated.
- `GET /workouts/heatmap`, `/days`, `/milestones`, `/dashboard` — calendar/feed reads.
- `POST /weight` — upsert a confirmed weigh-in.
- `POST /capture` — extract workouts (and meals) from free text; returns `suggestions`, `saved`, `resolution_issues`.
- `GET /meals`, `PATCH /meals/{id}` — meal reads/writes served on this surface but owned by the nutrition domain.

## Behavior and gotchas

- Every fitness write emits `write_effect(EffectResource.fitness)`; capture additionally emits `EffectResource.suggestions`.
- Effect declarations go through `app.core.effects` (`EffectResource` + `write_effect`), never raw string tokens.
- Chart reads and capture default to the user-local clock (`app.core.time.today`) rather than server `date.today()`.
- MET lookup and text capture accept an optional injected `LLMClient`, defaulting to `get_llm_client(model=settings.extraction_model)`.
- Capture commits the `InputSource` before re-raising on extraction failure, so the user's text survives a 500.
- The capture-time calorie preview (`preview_calories_from_parsed`) is table-only (no AI) to stay fast; the AI MET fallback runs at materialization.
- `days.py`, `charts.py`, and `dashboard.py` read across nutrition, health_connect, goals, and profiles.

## Frontend

- There is no Fitness page (#555). `/fitness` redirects to `/health`; the Health page (`frontend/src/pages/Health.tsx`) renders Weight, Food, Sleep and Steps & workouts as cards from the page read model (`hooks/useHealthPage`, `components/health/HealthCard`). It has no text box, Capture button or pending-meal card: Jarvis writes through the Conversation, and a `fitness` Effect refreshes the page in place.
- Still used by cards and the Pane: `api/fitness.ts`, `types/fitness.ts`, `DayMealsList`, `DayWorkoutsList`, `WeightChart`, `WeightTrendChart`, `WorkoutHeatmap`, `DeficitChart`, `DietChart`, `CaloriesChip`.
- Hooks: `useFitnessDashboard`, `useFitnessDays`, `useFitnessMutations`.
- View Components: `fitness.weight_trend` (`WeightTrendView`), `fitness.deficit` (`DeficitView`).

## Tests

- `backend/tests/domains/test_fitness.py`, `test_fitness_calories.py`, `test_fitness_capture.py`, `test_fitness_charts.py`, `test_fitness_dashboard.py`, `test_fitness_days.py`, `test_fitness_errors_extraction.py`, `test_fitness_errors_lookup.py`, `test_fitness_foundation_migration.py`, `test_weight_logs.py`, `test_seed_foods_shape.py`.
- `backend/tests/test_fitness_integration.py`.
