# Mental domain

Owns mental-fitness logs (focus/meditation/mood sessions) and the focus system: habits and completions, the focus dashboard/overview, the rule-based focus coach, and the plan-vs-reality overlay for planner focus blocks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `MentalFitnessLog`, `MentalFocusHabit`, `MentalFocusHabitCompletion`.
- `schemas.py` — log, habit, focus dashboard/overview/coach models.
- `service.py` — log CRUD, focus-habit lifecycle, focus summary/dashboard/overview, journal-driven habit matching.
- `coach_service.py` — focus coach assembly: trend, today drill-in, LLM-composed suggestions.
- `coach_signals.py` — four rule-based signal detectors.
- `reality_overlay.py` — per-block opens and lost-time overlay for planner focus/task blocks.
- `router.py` — HTTP surface, mounted at `/api/mental`.

## Model and invariants

- `MentalFitnessLog.status` defaults to `pending_review`; recent reads include `confirmed` and `pending_review`.
- `MentalFocusHabitCompletion` is unique per `(user_id, habit_id, date)`; `status` defaults to `done`, `source` to `manual`.
- Deactivating or deleting a habit is a soft delete: `active=False`, never a row removal.
- Default habits are seeded on first read: Phone away, 10m meditation, Site blocker on.
- Coach detectors have explicit minimums — ≥3 sessions per time bucket, ≥5 sessions per category, ≥20 opens/week, a 15-point follow-through drop. With no signal, the coach returns no suggestions and makes no LLM call.
- `reality_overlay` marks an open "big" at ≥5 minutes (300 s).

## Endpoints (`/api/mental`)

- `GET/POST /logs`, `GET/PATCH/DELETE /logs/{id}` — mental-fitness log CRUD.
- `GET/POST /focus-habits`, `PATCH/DELETE /focus-habits/{id}` — habit CRUD (delete = deactivate).
- `PUT /focus-habits/{id}/completion`, `DELETE /focus-habits/{id}/completion` — tick/untick for `?date=`.
- `GET /focus-dashboard?date=`, `GET /focus-overview?date=&weeks=`, `GET /focus-coach?weeks=` — focus read models.

## Behavior and gotchas

- Mental-log writes and habit/completion writes declare the `mental` Effect via `write_effect(EffectResource.mental)`.
- The recent-logs window and coach "today" resolve through `app.core.time` (`today(db, user_id)`), so days are the user's local days, not server-local.
- Focus summaries read across planner (`TimeBlock`, `SessionFeedback`), wellbeing, and guidelines (`parse_daily_focus_target`).
- Journal entries auto-complete matching habits via `complete_focus_habits_from_journal`, skipping intent-like sentences (`should`, `need to`, `tomorrow`, …).
- Wellbeing source labels canonicalize YouTube web + Android into one "YouTube" bucket.
- The focus coach composes suggestions with an injected `LLMClient` (defaulting to `get_llm_client(model=settings.simple_model)`), falling back to the raw signal text on failure.
- `planner/compute_day.py` calls `get_reality_overlay` to attach reality data to focus blocks.

## Frontend

- `frontend/src/pages/MentalHealth.tsx` (route `/mental-health`), `api/mental.ts`, `types/mental.ts`, `components/MentalFocusDashboard.tsx`, `hooks/useMentalFocusDashboard.ts`.

## Tests

- `backend/tests/domains/test_mental.py`, `test_focus_coach.py`, `test_reality_overlay.py`.
