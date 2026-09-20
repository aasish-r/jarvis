# Daily reflections domain

Owns the once-a-day AI reflection: a short narrative and one reflection question for a user's local calendar date. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `DailyReflection`, the persisted day reflection.
- `schemas.py` — `DailyReflectionResponse`.
- `service.py` — read and lazy generation (`get_by_day`, `generate_if_missing`).
- `router.py` — HTTP surface, mounted at `/api/daily-reflections`.

## Model and invariants

- Table `daily_reflections`; one row per `(user_id, date)` (`uq_user_daily_reflection`).
- Fields: `date`, `narrative`, `reflection_question`, `push_level_used`, `generated_at`.
- Generation is idempotent: `generate_if_missing` returns the existing row for a date without calling the LLM.

## Endpoints (`/api/daily-reflections`)

- `GET ""?date=YYYY-MM-DD` — the saved reflection for that date; **404** when none exists.
- The router is read-only. Generation is triggered by the scheduler, not by HTTP.

## Behavior and gotchas

- `generate_if_missing` reads `push_level` from the settings domain, aggregates the day via `app.ai.narration.aggregate_day`, calls the LLM through the injected `LLMClient` (defaulting to `get_llm_client()`), and logs the call to the audit domain.
- Every generated reflection declares the `journal` Effect (`write_effect(EffectResource.journal)`); the `journal` resource owns the `journal-reflections` query key. The scheduler path collects it but never drains it.
- The scheduler's `_scheduled_reflections_job` (`app/core/scheduler.py`) runs every minute and, at **22:00 local** for each user's timezone, calls `generate_daily_for_user`, which commits the reflection. The same job at 23:00 extracts journal entries and creates the next-day reminder.
- User scoping is by `user_id` on every read; no cross-user reads.

## Frontend

- `frontend/src/components/DailyReflection.tsx`, rendered by `frontend/src/pages/Journal.tsx`.
- API/types: `frontend/src/api/journal.ts` (`getDailyReflection`), `frontend/src/types/journal.ts`.

## Tests

- `backend/tests/domains/test_daily_reflections.py` — uniqueness, idempotent generation, route 200/404, migration dedupe.
