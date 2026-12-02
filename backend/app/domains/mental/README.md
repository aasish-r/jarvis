# Mental domain

Owns the focus system: habits and completions, the focus dashboard/overview (including the focus trend behind Progress), and the plan-vs-reality overlay for planner focus blocks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `MentalFocusHabit`, `MentalFocusHabitCompletion`.
- `schemas.py` — habit, focus dashboard/overview/trend models.
- `service.py` — focus-habit lifecycle, focus summary/dashboard/overview, focus trend (`compute_trend`, `compute_follow_through`), journal-driven habit matching.
- `reality_overlay.py` — per-block opens and lost-time overlay for planner focus blocks. Reads wellbeing's public `sessions` seam (`group_sessions`, `session_seconds`) instead of importing rollup internals.
- `router.py` — HTTP surface, mounted at `/api/mental`.

## Model and invariants

- `MentalFocusHabitCompletion` is unique per `(user_id, habit_id, date)`; `status` defaults to `done`, `source` to `manual`.
- Deactivating or deleting a habit is a soft delete: `active=False`, never a row removal.
- Default habits are seeded on first read: Phone away, 10m meditation, Site blocker on.
- `reality_overlay` marks an open "big" at ≥5 minutes (300 s).

## Endpoints (`/api/mental`)

- `GET/POST /focus-habits`, `PATCH/DELETE /focus-habits/{id}` — habit CRUD (delete = deactivate).
- `PUT /focus-habits/{id}/completion`, `DELETE /focus-habits/{id}/completion` — tick/untick for `?date=`.
- `GET /focus-dashboard?date=`, `GET /focus-overview?date=&weeks=` — focus read models. `focus-overview` carries `progress` (the focus trend over the `weeks` window).

## Behavior and gotchas

- Habit/completion writes declare the `mental` Effect with `write_effect(EffectResource.mental)`.
- **Mood logging was removed (#550).** `MentalFitnessLog` (mood / meditation / focus *session* logs), its `/logs` CRUD, the `mental.log_session` / `mental.delete_log` Capabilities, journal extraction of `mood`/`mental` items and the `mood`/`mental` suggestion materializers are gone; migration `2026_12_01_drop_mental_fitness_logs` dropped the table and its data (no export).
- The recent-logs window resolves through `app.core.time` (`today(db, user_id)`), so days are the user's local days, not server-local.
- Focus summaries read across planner (`TimeBlock` focus blocks only, `SessionFeedback`), wellbeing, and rule memories (`parse_daily_focus_target` over active memories of kind `rule` that apply that weekday; a rule with no schedule weekdays applies every day). The overview's `rules` list is the same rule evidence.
- Focus minutes (`today_focus_minutes`, the dashboard's `actual_focus_minutes`) come from focus blocks alone: planned minutes minus in-block distraction. Since #550 there are no manual focus-session minutes and no mood-derived `quality_score` on the dashboard stats. `focus_quality` / `work_quality` on the trend are session-feedback ratings and are unrelated.
- Journal entries auto-complete matching habits via `complete_focus_habits_from_journal`, skipping intent-like sentences (`should`, `need to`, `tomorrow`, …).
- Wellbeing read models canonicalize source labels (YouTube web + Android into one "YouTube" bucket, Android packages into app names).
- The reality overlay deliberately keeps **raw** labels (`instagram.com`, `com.instagram.android`) even though the boundaries come from the same wellbeing sessions seam. Unifying those labels is a product decision, not part of the seam.
- The old focus-coach surface (the "Coaching" section, `GET /focus-coach`, LLM-composed suggestions) was retired; only the focus trend that powers Progress remains.
- `planner/compute_day.py` calls `get_reality_overlay` to attach reality data to focus blocks.

## Frontend

- `frontend/src/pages/MentalHealth.tsx` (route `/focus`, its own top-nav entry next to Planner since #555; `/mental-health` redirects there keeping the query), `api/mental.ts`, `types/mental.ts`, `components/MentalFocusDashboard.tsx`, `hooks/useMentalFocusDashboard.ts`.

## Tests

- `backend/tests/domains/test_mental.py` (habits, focus dashboard/overview; the dashboard test pins block-only minutes and no `quality_score`; the log CRUD is gone), `test_focus_trend.py`, `test_reality_overlay.py`.
