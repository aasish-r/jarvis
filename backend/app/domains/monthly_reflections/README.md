# Monthly reflections domain

Owns the month-scoped AI reflection: a narrative and one reflection question covering a calendar month, generated from journals, goals, goal progress, and wellbeing. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `MonthlyReflection`, the persisted monthly reflection.
- `schemas.py` — `MonthlyReflectionResponse`.
- `service.py` — read, history, and lazy generation (`get_by_month`, `get_latest`, `list_history`, `generate_if_missing`).
- `router.py` — HTTP surface, mounted at `/api/monthly-reflections`.

## Model and invariants

- Table `monthly_reflections`; one row per `(user_id, month_start)` (`uq_user_monthly_reflection`).
- `month_start` is the first day of the month; fields also include `narrative`, `reflection_question`, `push_level_used`, `generated_at`.
- Generation is idempotent: `generate_if_missing` returns an existing month without calling the LLM.

## Endpoints (`/api/monthly-reflections`)

- `GET ""?month=YYYY-MM-01` — the saved reflection for that month; **404** when none exists.
- `GET /history` — all of the user's monthly reflections, newest first.
- The router is read-only; generation is scheduler-driven.

## Behavior and gotchas

- `generate_if_missing` gathers journal `InputSource` entries, **active** `Goal`s, and `GoalProgress` for the month, plus a wellbeing summary fetched through the wellbeing service boundary (never raw wellbeing tables), then calls the LLM through the injected `LLMClient` (defaulting to `get_llm_client()`) and logs to the audit domain.
- A generated reflection declares the `journal` Effect (`write_effect(EffectResource.journal)`); the `journal` resource owns the `monthly-reflections` history key.
- Month end is derived arithmetically (`replace(day=28) + 4 days` → next month start minus one day).
- The scheduler's `_scheduled_reflections_job` at **22:00 local on the 1st** generates the reflection for the *previous* month.
- User scoping is by `user_id` on every read.

## Assistant read (T2/#301)

- `reflections.monthly` (`app/ai/capabilities/reflections.py`) reads the stored reflection for a local month (default: the current month, then `service.get_latest`). It returns the narrative and reflection question as prose plus structured fields.
- A date inside the month anchors to its first day, matching `month_start`.
- The read is a pure query: it never calls `generate_if_missing`, so it cannot create a reflection. Owner scoping is the `user_id` filter in `get_by_month`/`get_latest`.
- A missing explicit month answers honestly ("Nothing generated for the month of …"); no-argument lookups fall back to the latest stored row.

## Frontend

- `frontend/src/components/MonthlyReflection.tsx`, rendered by `frontend/src/pages/Journal.tsx`.
- API/types: `frontend/src/api/journal.ts` (`getMonthlyReflection`, `getMonthlyReflectionHistory`), `frontend/src/types/journal.ts`.

## Tests

- `backend/tests/domains/test_monthly_reflections.py` — uniqueness, idempotent generation, history and scoping.
