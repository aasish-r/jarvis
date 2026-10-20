# Weekly summaries domain

Owns the week-scoped AI summary: narrative, patterns, wins, a live promises view, and one reflection question for a week, generated from journals, active goals, goal progress, and wellbeing. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `WeeklySummary`, the persisted weekly summary.
- `schemas.py` — `WeeklySummaryResponse`, `WeeklySummaryPreview`, `GenerateRequest`.
- `service.py` — read, history, and generation (`get_by_week`, `get_latest`, `list_history`, `generate_if_missing`, `generate`), plus `_attach_promises` and `PROMISES_VIEW_SINCE`.
- `router.py` — HTTP surface, mounted at `/api/weekly-summary`.

## Model and invariants

- Table `weekly_summaries`; one row per `(user_id, week_start)` (`uq_user_week`).
- `week_start` is a Monday; `week_end = week_start + 6 days` (computed, never stored).
- Fields: `narrative`, `patterns` (JSON list), `wins` (JSON list, nullable), `promises` (JSON list, historical), `reflection_question`, `push_level_used`, `generated_at`.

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

## Promises view (#189)

`promises` is no longer extracted by the prompt. It is a **read over open commitments** — the same object the coach tracks and resolves — because two promise systems drift the moment one of them resolves.

- **Live weeks.** For a summary whose `week_start >= PROMISES_VIEW_SINCE` (`2026-10-12`, the week the view shipped for), `promises` is computed from `coaching.commitments.open_commitments_in_week`: `status == open` and either `due_at` inside the week or, when `due_at` is null, `check_back_at` inside it. Each entry is `{text, source_date}` where `source_date` is that date — the shape the frontend already expects.
- **Historical weeks.** A summary whose `week_start < PROMISES_VIEW_SINCE` returns its stored `promises` JSON unchanged. Rewriting a past week's report from today's promise table would invent a past that never happened, so the column is frozen history, not a cache.
- **The column is never rewritten by a read.** `_attach_promises` uses `sqlalchemy.orm.attributes.set_committed_value`, so the ORM sees the view without marking the row dirty. Regeneration also leaves the column alone (the prompt no longer produces promises), which is what keeps old weeks intact.
- **The prompt and result changed.** `weekly_summary_prompt` no longer asks for promises and explicitly says the coach tracks them; `WeeklySummaryResult` dropped the field. Old model output containing `promises` still parses because Pydantic ignores unknown fields. No backfill.
- **Direction of the edge.** This domain imports `coaching`; `coaching` never imports weekly summaries. The view helper lives in `coaching.commitments` so the dependency is one-way and `test_domain_import_graph.py` stays green.

## Frontend

- `frontend/src/components/WeeklyReflection.tsx`, `WeeklyReflectionBellItem.tsx`, rendered by `frontend/src/pages/Journal.tsx` and the bell dropdown.
- The interactive four-step review is `frontend/src/components/WeeklyReviewCoach.tsx` (#188), served by `/api/coaching/review/*`.
- API/types: `frontend/src/api/weekly-summary.ts`, `frontend/src/api/journal.ts`, `frontend/src/types/journal.ts`.

## Tests

- `backend/tests/domains/test_weekly_summaries.py`.
- `backend/tests/test_weekly_summary_wellbeing.py`, `backend/tests/test_weekly_summary_prompt.py`.
- `backend/tests/domains/test_weekly_promises_view.py` (#189: open-only, per-week, historical JSON frozen, prompt no longer asks).
