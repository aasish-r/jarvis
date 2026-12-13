# Goals domain

Owns the user's goals (optionally nested) and the progress notes recorded against them. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Goal` and `GoalProgress`.
- `schemas.py` — `GoalCreate`, `GoalUpdate` (no `status`), `GoalStatusUpdate`, and the `GoalProgressCreate` payload (also the extraction shape; an extra field such as an old client's `sentiment` is ignored).
- `service.py` — goal CRUD, parent validation, status/`finished_at` handling; Effects.
- `progress_service.py` — progress entry create/list (`create_progress`, `list_progress`); no HTTP route, written by suggestion approval and read by the progress and weekly-summary services; Effects.
- `measures.py` — a measured goal's current value, derived from data on every read (below).
- `aggregation.py` — per-goal task-count aggregations (`list_open_goals`, `list_momentum`) (the backend Widgets that read them were removed in #578; tests still pin the effort predicate through them), plus the commitments read (below). Its "today" / last-week windows resolve through `app.core.time.today` (ADR-0008).
- `router.py` — HTTP surface, mounted at `/api/goals`.

## Model and invariants

- `Goal` fields include `name`, `description`, `why`, `category`, `life_area` (`work | personal`), `parent_goal_id`, `target_value`/`target_unit`, `current_value`, `deadline`, `status`, `finished_at`.
- `measure` (nullable, #555, ADR-0061) is what a health goal's progress is read from: `weight | sleep | steps | workouts | kcal`. Set through REST and `goals.create`/`goals.update`; the migration backfilled each profile's primary `kg` goal to `weight`.
- `status` is `active | inactive | completed`; there is ONE status change, `service.update_goal_status`, which rejects any other value and owns `finished_at` (set on moving to `completed`, cleared on moving away). The status endpoint and `goals.update` (whose `status` is that same Literal) both go through it; `PATCH /{goal_id}` has no `status` field and ignores one.
- Parent hierarchy: a goal cannot parent itself and parent cycles are rejected. `life_area` is inherited from the parent when omitted.
- `current_value` is set explicitly (via PATCH) for a goal without a `measure`; progress entries do not recompute it.
- **Derived current value (#555):** for a goal with a `measure`, `service.py` replaces `current_value` with the number `measures.py` reads on every `list_goals`, `get_goal`, create, update and status change, so `GET /api/goals`, `GET /api/goals`, the `goals.list` Capability and the Health page show the same number and nobody types progress. `weight` = latest confirmed weigh-in (kg); `sleep` = average hours over the last 7 completed nights (sleep logs and Health Connect, via `sleep.service.read_sleep_inference`); `steps` = this local week's steps (Health Connect days, plus logged step walks on days it has none); `workouts` = this week's confirmed workouts (0 once any workout exists); `kcal` = average kcal a day over the last 7 days with meals. The value is set as loaded state (`set_committed_value`), so a read never writes the row; with no data yet the stored value stands. A PATCH of `current_value` on a measured goal is overridden by the data on the response. `measures.py` names the fitness and Health Connect tables (`weight_logs`, `physical_fitness_logs`, `health_connect_daily_activity`) as lightweight `table()` clauses instead of importing those domains, because fitness imports the goals service and the import would close a domain cycle; it imports nutrition models and the sleep read directly.
- `GoalProgress` fields: `note`, `date`, `status` (default `confirmed`), optional `source_id` (FK to `input_sources`).
- `list_progress` returns entries for a goal, newest `date` first.

### Habits (a derived view over goal-linked repeating tasks; the wire field is still `commitments`)

A **Habit** is the user-facing word for this derived view (ADR-0046); it is not a noun in this domain: it is an ordinary recurring task whose `goal_id` is set (see `GLOSSARY.md`, ADR-0044). Nothing about it is stored — no table, column, status or counter.

`list_goal_commitments(db, user_id, goal_ids, week_start, week_end, today)` returns one entry per goal-linked series with `series_id`, `goal_id`, `title`, `cadence`, `cadence_kind`, `period`, `repeat` (the rule the habit row's editor opens), `since`, `stopped_at`, `planned_this_week`, `done_this_week`, `left_this_week` and seven `states` (`done | skipped | missed | open | planned | not_planned`). The counting contract:

- The week is the user's **local** Monday-anchored span (`core.time.week_span`) supplied by the caller; never a server date.
- The **past** comes from occurrence rows bucketed by `scheduled_date` — a late tick inside the two-day grace still scores its planned day.
- The **future** is derived from the series' repeat rule. No future row is ever created (ADR-0037).
- A **soft-deleted** occurrence is not part of the plan and is never re-derived from the rule, even for today or later.
- **Missed** (system auto-close) and **skipped** (user) stay distinct (ADR-0038); neither counts as done.
- `planned_this_week` is the whole plan; `left_this_week` is only what is still actionable (today and later), so a past Missed day never reads as "left".
- A **quota** series (`cadence="quota"`, ADR-0045) branches the same contract: `planned_this_week` = the target snapshot (its first completion's `quota_target` in the period, else `target_count`), `done_this_week` = the **sum of its counted completions** (`quota_count`, so "twice today" counts twice) in the period, `left_this_week = max(0, planned - done)`, and day states are only `done` / `not_planned` (never `planned`/`open`). Every row carries additive `cadence_kind` (`date_set` | `quota`) so a surface can branch without parsing the label, and additive `period` (`week` | `month`) so the copy words the quota's own unit; the quota cadence label is ``3 times a week`` / ``3 times a month``. The shipped field names keep `_this_week` for wire compatibility even on a monthly quota; `period` is the unit authority.
- A **stopped** series keeps its history and gets no future expectation. Stopping (and editing the rule) goes through the tasks domain's series-addressed `PATCH /api/tasks/series/{id}`, so the Goals habit row can act on any day; `repeat` reads `null` once stopped and the row hides its edit/stop affordances.
- The additive `repeat` field is the current rule, so the habit row can open the one repeat editor without fetching an occurrence row (a quota has none, and a date-set habit has none on a non-habit day).
- Each series and its occurrences are read in two batched queries, not per goal.

Every goal-linked series is listed — including one created from the Tasks page — with no row cap, so a goal card shows all its habits. The read is surfaced by the REST list route (`GET /api/goals` adds `commitments` per goal) and by the `goals.list` Capability payload; the Progress day detail reuses it via its own additive block.

## Goal delete (soft, #576)

Deleting a goal stamps `Goal.deleted_at`; nothing else is touched. Its progress notes and its linked tasks and habits keep their `goal_id`, so `POST /{goal_id}/restore` (Undo) brings the goal back with all of them. While deleted the goal is absent from `list_goals`, `get_goal`, the aggregation and progress reads, the Health page's goal links and the planner's goal lookup. `delete_goal` emits both the `goals` and `tasks` Effects and returns how many habits the goal has (the `goals.delete` Capability preview names them). There is no purge job. A goal progress note deletes the same way (`GoalProgress.deleted_at`): `DELETE /{goal_id}/progress/{id}` and `POST .../restore`. Progress notes carry no mood (the `sentiment` column is gone).

## Endpoints (`/api/goals`)

- `GET ""`, `POST ""` — list/create goals.
- `PATCH/DELETE /{goal_id}` — update (not status)/soft-delete (#576); `POST /{goal_id}/restore` undoes a delete. There is no single-goal GET; read via the list.
- `PATCH /{goal_id}/status` — set `active | inactive | completed`.
- `DELETE /{goal_id}/progress/{id}` soft-deletes one progress note and `POST /{goal_id}/progress/{id}/restore` undoes it (progress notes are read through the goal history).

## Behavior and gotchas

- Goal writes emit the `goals` Effect; progress writes emit both `goals` and `progress`. A goal delete also emits `tasks` because the goal's recurring tasks lose their goal while it is hidden.
- `update_goal` resolves the parent (and thus `life_area`) only when `parent_goal_id` is in the patch; a `status` in the patch is applied last through `update_goal_status`.
- `goals.update`: the schema is read with `exclude_unset`, so an explicit null clears a nullable field (`deadline`, `parent_goal_id`, `target_value`, `target_unit`, `measure`) and empties `description`/`why`; a null on a NOT NULL field (`name`, `category`, `life_area`, `current_value`, `status`) is ignored. The undo records the prior value of every changed field, including None, so undo restores empty fields.
- Downstream: tasks infer their `life_area` from an owned goal; progress is read by progress/monthly-reflection services and can be created by suggestion materialization.
- Orphan `goal_progress` extractions are demoted to events by the suggestions domain rather than stored against a goal.

## Frontend

- `pages/Goals.tsx` is the one goals workspace (#554): two columns on a wide window (`useIsWideLayout`), the list stacked above the goal below it. Left, `components/GoalWorkspaceList.tsx`: top-level goals with sub-goals indented under a left rule, life-area chip, one summary line (this week's habit completions, else the target) and "+ New goal". Right, the selected goal: `components/GoalWorkspaceHeader.tsx` (name, why, life-area and status chips, target, deadline, Edit / Deactivate–Activate (the `goals.update` Capability action of the `goals.list` View Component) / Delete (a soft delete with an Undo toast, no confirmation, through `components/GoalDeleteButton.tsx` and `hooks/useGoalDelete.ts`, the same on the page, the Workspace and the Pane); a sub-goal gets a "‹ parent" link), **Habits** (`CommitmentRow` per habit, the goal's own first then each sub-goal's grouped under its name; Edit habit / Stop habit through the series route; "+ Add a habit" opens the habit quick-add), **History** (`components/GoalHistory.tsx`) and **Progress notes** (`components/GoalProgressNotes.tsx`: the latest 3, "N earlier notes" expands in place, "Show fewer"; each note has Delete with an Undo toast and shows no mood).
- Selection lives in the URL: `/goals?goal=<id>` selects any goal (active or not, top-level or sub-goal); no or an unknown id selects the first active top-level goal (`GET /api/goals` lists oldest first, by `created_at` then id; `progress.summary` defaults to the same goal). `/progress` redirects to `/goals`; the nav no longer offers Progress.
- `api/goals.ts`, `types/goals.ts`, `hooks/useGoals.ts`, `components/GoalCard.tsx` (the edit form), `CreateGoalForm.tsx`, `GoalFilterBar.tsx`.
- The Assistant's Pane goal list (`goals.list`): tapping a goal's name navigates to `/goals?goal=<id>`, opening that goal on the Goals page with the Conversation still open; there is no read-only goal dialog any more (#554).
- Registered View Component `goals.list` (the Assistant's Pane list); its actions map to `goals.update` / `goals.delete` Capabilities.
- `updateGoalStatus` is exported from `api/tasks.ts`, not `api/goals.ts`.

## Tests

- Backend: `backend/tests/domains/test_goal_measures.py` (derived current value across REST, `goals.list` and Health), `backend/tests/domains/test_goals.py`, `test_goal_progress.py` (service and payload), `test_goal_status.py`, `test_goals_why.py`, `test_goal_context_why.py`; `backend/tests/test_capabilities_goals.py`, `test_goal_decomposer.py`, `test_goal_nudge_composer.py`, `test_goal_nudges.py`.
- Frontend: `frontend/src/__tests__/pages/Goals.test.tsx` (two-column workspace, `?goal=` selection, parent link, sub-goal habit grouping, stacked layout, habit edit/stop through the series route), `components/GoalWorkspaceList.test.tsx`, `CreateGoalForm.test.tsx`, `GoalCard.test.tsx`, `GoalFilterBar.test.tsx`, `viewComponents/GoalListView.test.tsx` (the Pane goal name opens `/goals?goal=<id>`), `components/GoalHistory.test.tsx` and `GoalProgressNotes.test.tsx` (History calendar, Done list, notes feed, error/retry, Effects refresh).
- Commitments: `backend/tests/domains/test_goal_commitments.py`, `backend/tests/test_capabilities_goals.py`; frontend `viewComponents/GoalListView.test.tsx`; the goal-history read in `backend/tests/domains/test_goal_history.py`.
