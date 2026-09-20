# Goals domain

Owns the user's goals (optionally nested) and the progress notes recorded against them. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Goal` and `GoalProgress`.
- `schemas.py` — `GoalCreate`, `GoalUpdate`, `GoalStatusUpdate`, and progress payloads.
- `service.py` — goal CRUD, parent validation, status/`finished_at` handling; Effects.
- `progress_service.py` — progress entry create/list; Effects.
- `aggregation.py` — per-goal task-count aggregations (`list_open_goals`, `list_momentum`) read by the `open_goals` and `momentum` widgets. Its "today" / last-week windows resolve through `app.core.time.today` (ADR-0008).
- `router.py` — HTTP surface, mounted at `/api/goals`.

## Model and invariants

- `Goal` fields include `name`, `description`, `why`, `category`, `life_area` (`work | personal`), `parent_goal_id`, `target_value`/`target_unit`, `current_value`, `deadline`, `status`, `finished_at`.
- `status` is `active | inactive | completed`; the status endpoint enforces that Literal. Moving to `completed` sets `finished_at`; moving away clears it.
- Parent hierarchy: a goal cannot parent itself and parent cycles are rejected. `life_area` is inherited from the parent when omitted.
- `current_value` is set explicitly (via PATCH); progress entries do not recompute it.
- `GoalProgress` fields: `note`, `sentiment` (default 3), `date`, `status` (default `confirmed`), optional `source_id` (FK to `input_sources`).
- `list_progress` returns entries for a goal, newest `date` first.

## Endpoints (`/api/goals`)

- `GET ""`, `POST ""` — list/create goals.
- `GET/PATCH/DELETE /{goal_id}` — read/update/hard-delete.
- `PATCH /{goal_id}/status` — set `active | inactive | completed`.
- `GET/POST /{goal_id}/progress` — list/create progress entries.

## Behavior and gotchas

- Goal writes emit the `goals` Effect; progress writes emit both `goals` and `progress`.
- `update_goal` resolves the parent (and thus `life_area`) only when `parent_goal_id` is in the patch; PATCH accepts a free-text `status`, so prefer the status endpoint for the guarded transition.
- Downstream: tasks infer their `life_area` from an owned goal; progress is read by progress/monthly-reflection services and can be created by suggestion materialization.
- Orphan `goal_progress` extractions are demoted to events by the suggestions domain rather than stored against a goal.

## Frontend

- `pages/Goals.tsx`, `api/goals.ts`, `types/goals.ts`, `hooks/useGoals.ts`, `components/GoalCard.tsx`, `CreateGoalForm.tsx`, `GoalFilterBar.tsx`.
- Registered View Component `goals.list`; its actions map to `goals.update` / `goals.delete` Capabilities.
- `updateGoalStatus` is exported from `api/tasks.ts`, not `api/goals.ts`.

## Tests

- Backend: `backend/tests/domains/test_goals.py`, `test_goal_progress.py`, `test_goal_status.py`, `test_goals_why.py`, `test_goal_context_why.py`; `backend/tests/test_capabilities_goals.py`, `test_goal_decomposer.py`, `test_goal_nudge_composer.py`, `test_goal_nudges.py`.
- Frontend: `frontend/src/__tests__/pages/Goals.test.tsx`, `CreateGoalForm.test.tsx`, `GoalCard.test.tsx`, `GoalFilterBar.test.tsx`, `viewComponents/GoalListView.test.tsx`.
