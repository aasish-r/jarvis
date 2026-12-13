# Progress domain

Owns the read-only **goal history** behind the Goals page's History calendar, Done list and Progress notes feed, and the week read the Assistant answers with. It has no `models.py`; it reads other domains and writes nothing. This README is the living record of what the domain does; update it when behavior changes.

Vocabulary: **Habit**, **progress note** (a goal's dated note: date and text, no mood rating). There are no streaks, scores or percentages anywhere in this domain, and an empty day is quiet.

## Files

- `schemas.py` — `GoalHistoryResponse`, `GoalHistoryDay`, `GoalHistoryDoneItem`, `GoalHistoryNote`.
- `service.py` — `build_goal_history` (the history read) and `build_week_summary` (the Assistant's week read).
- `router.py` — HTTP surface, mounted at `/api/progress`.

## Model and invariants

- No tables. The domain owns no persisted state and produces no Effects.
- **Roll-up**: a goal's history covers the goal plus all of its descendant goals, any status. Each item and note carries `goal_id`/`goal_name` so the UI can label the sub-goal.
- **Habit done** (`kind: "habit"`): a goal-linked recurring task whose state for that date is `done` in `app.domains.goals.aggregation.list_goal_commitments` — the one counting contract. Past days are bucketed by `scheduled_date` (a late tick inside the grace keeps its planned day); a quota counts on its counted completion day. One item per habit per day; `series_id` is set.
- **Task done** (`kind: "task"`): a one-off task (`series_id IS NULL`, not soft-deleted) linked to the goal or a descendant, `status == "done"`, bucketed by the **local** date of `completed_at` (ADR-0008). `task_id` is set. A habit occurrence is never also a task item.
- A day after the owner's local today always has `done: []`.
- **Notes** are every progress note of the goal and its descendants, all dates (not limited to the window), newest `date` first.

## Endpoints (`/api/progress`)

- `GET /goal-history?goal_id&start&end` — `goal_id` is required and may be any goal the owner has (active or not, top-level or sub-goal); 404 when it is not theirs. `start`/`end` are inclusive local dates: both omitted is the owner's current local month, and a single bound takes the other from its own month. A reversed window or one longer than 62 days is a 422. `days` has one entry per date in the window; done one-off tasks are read only for the window's UTC instants.
- The old `GET /transformation-calendar` and its per-day quality signals (proof, plan integrity, focus depth, recovery, captions, challenge, fronts, weekly wins) are gone, as are the planner-slot and mental-focus cross-reads.

## Assistant read

- `build_week_summary(db, user_id, *, week_start=None, goal_id=None, today=None)` snaps the anchor to that week's Monday (`core.time.week_span`), picks the goal (an explicit id is any owned goal; otherwise the goal the Goals page opens on: the first active top-level goal, else the first top-level goal) and reads the same history the page shows over the week. It returns days with something done, habit completions done of planned (from the commitments read), the week's Done items (habits and tasks), the week's progress notes, and the quiet-week state (`days_with_done <= 2`). No goal returns an honest empty summary.
- `progress.summary` (`app/ai/capabilities/progress.py`) renders it as prose; read-only, no View Component. Its text never speaks of proof, recovery or focus.

## Frontend

- `frontend/src/api/progress.ts` (`getGoalHistory`), `frontend/src/types/progress.ts`, `frontend/src/hooks/useGoalHistory.ts` (the one shared query, `staleTime: 0` so a section refetches on mount), `queryKeys.progress.goalHistory`; refreshed by the `tasks`, `goals` and `progress` Effects (`frontend/src/lib/effects.ts`). Components: `GoalHistory.tsx`, `GoalProgressNotes.tsx`.

## Tests

- `backend/tests/domains/test_goal_history.py` — roll-up, habits via the commitments contract (late tick, quota), one-off tasks by local `completed_at`, no future items, local-month default, window validation and single-bound defaults, notes (all dates, newest first), ownership.
- `backend/tests/test_capabilities_bell_progress_health.py` — `progress.summary`.
- The commitments contract lives in `backend/tests/domains/test_goal_commitments.py`.
