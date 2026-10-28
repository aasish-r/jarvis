# Weekly summaries domain

Owns the week-scoped AI summary: narrative, patterns, wins, and one reflection question for a week, generated from journals, active goals, goal progress, and wellbeing. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `WeeklySummary`, the persisted weekly summary.
- `schemas.py` — `WeeklySummaryResponse`, `WeeklySummaryPreview`, `GenerateRequest`.
- `service.py` — read, history, and generation (`get_by_week`, `get_latest`, `list_history`, `generate_if_missing`, `generate`).
- `router.py` — HTTP surface, mounted at `/api/weekly-summary`.

## Model and invariants

- Table `weekly_summaries`; one row per `(user_id, week_start)` (`uq_user_week`).
- `week_start` is a Monday; `week_end = week_start + 6 days` (computed, never stored).
- Fields: `narrative`, `patterns` (JSON list), `wins` (JSON list, nullable), `reflection_question`, `push_level_used`, `generated_at`.

## Endpoints (`/api/weekly-summary`)

- `GET /history` — newest three summaries as previews (narrative truncated to 160 chars).
- `GET /latest` — most recent summary; **404** when none.
- `GET ""?week=YYYY-MM-DD` — summary for a `week_start`; **404** when none.
- `POST /generate` — generate (or regenerate) the summary for `week_start`; returns it.

## Behavior and gotchas

- `generate` upserts: if a summary already exists for the week, its fields are overwritten rather than duplicated. It reaches the LLM through the injected `LLMClient` (defaulting to `get_llm_client()`), and declares the `journal` Effect (`write_effect(EffectResource.journal)`) so the weekly-summary history key is reconciled.
- `GET` responses attach a **live-computed** `wellbeing_week` (top 5 categories, top 3 distractions) via the wellbeing service; absent when the user had zero active seconds. It is not persisted on the row.
- `POST /generate` piggybacks two side effects after the summary, each in its own `try/except` so a failure does not fail the request: goal→task decomposition creating **pending suggestions**, and goal nudge generation.
- The scheduler's weekly job (at 22:00 local on Sunday, covering the just-ended week) calls `generate_if_missing` and, only when a row was newly created, emits a `weekly_reflection_ready` notification.
- `patterns` and `reflection_question` also feed the backend Widgets `patterns` and `week_question` (`app/widgets/registry.py`, ADR-0016).
- `wins` are things **actually completed**; `patterns` and the narrative never fold an intention into a win.
- There is no separate promise list: a promise is an ordinary task, so the summary has no `promises` field and no live promise view.

## Assistant read (T2/#301)

- `reflections.weekly` (`app/ai/capabilities/reflections.py`) reads the stored summary for the Monday-anchored week containing a date (default: the current week, then `service.get_latest`). It returns the narrative, patterns, wins and reflection question as prose plus structured fields.
- The week is anchored with `core.time.week_span` (ISO Monday), matching `week_start`; a mid-week date resolves to the same stored row.
- The read is a pure query: it never calls `generate`/`generate_if_missing`, so it cannot create or regenerate a summary. Owner scoping is the `user_id` filter in `get_by_week`/`get_latest`.
- A missing explicit week answers honestly ("Nothing generated for the week of …"); no-argument lookups fall back to the latest stored row.

## Frontend

- `frontend/src/components/WeeklyReflection.tsx`, `WeeklyReflectionBellItem.tsx`, rendered by `frontend/src/pages/Journal.tsx` and the bell dropdown.
- The interactive four-step review is `frontend/src/components/WeeklyReviewCoach.tsx` (#188), served by `/api/coaching/review/*`.
- API/types: `frontend/src/api/weekly-summary.ts`, `frontend/src/api/journal.ts`, `frontend/src/types/journal.ts`.

## Tests

- `backend/tests/domains/test_weekly_summaries.py`.
- `backend/tests/test_weekly_summary_wellbeing.py`, `backend/tests/test_weekly_summary_prompt.py`.
