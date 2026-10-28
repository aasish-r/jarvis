# Progress domain

Owns read-only aggregation for the Progress page's **Transformation Calendar** — a per-day view of goal evidence, plan integrity, focus depth, and recovery across the user's goals. It has no `models.py`; it reads other domains and writes nothing. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `schemas.py` — response models (`TransformationCalendarResponse`, `ProgressDay`, `ProgressFront`, `ProgressWin`, `ProgressCommitment`, …).
- `service.py` — goal selection and the calendar builder that cross-reads goals, tasks, planner slots, and the mental focus dashboard.
- `router.py` — HTTP surface, mounted at `/api/progress`.

## Model and invariants

- No tables. The domain owns no persisted state and produces no Effects.
- Goal selection (`resolve_selected_goal`): an explicit `goal_id` must be `active`, else first `active` parent that has `active` children, else first `active` goal; `None` when the user has no active goals.
- A **front** is an active child goal; a flat goal with no active children is its own front.
- `ProgressDay` carries the day's `front_ids`, quality flags, `caption`, `wins`, and `challenge`.
- The calendar payload also carries an additive `commitments` list (the user-facing word is **habits**, ADR-0046): one `ProgressCommitment` per goal-linked recurring task in the selected goals, with the same per-day `states` the Goals card uses (`done | skipped | missed | open | planned | not_planned`). It is computed once for the requested month and rendered only in the **day detail** as **Habits** — there is deliberately no Commitments panel above the calendar (ADR-0044). Each row passes through `cadence_kind`, `period`, `planned_this_week` and `done_this_week` untouched from the goals read, so a quota day detail reads `done` / `not done · 2 of 3 this week` (or `this month` for a monthly quota) without parsing the cadence label (ADR-0045); a system-closed day keeps its `missed` state as the Missed evidence.

## Endpoints (`/api/progress`)

- `GET /transformation-calendar?goal_id&start&end` — the calendar for an inclusive `[start, end]`; defaults to the current calendar month when either bound is omitted. Returns an empty-state payload when no goal is selected.
- The commitments block is derived by `app.domains.goals.aggregation.list_goal_commitments` (the one counting contract); progress only places each series' states onto the requested days.

## Behavior and gotchas

- Per-day quality flags are derived: `goal_evidence` from goal progress, completed linked tasks, day fronts, or planned focus minutes; `plan_integrity` from completed linked tasks or clean focus blocks; `focus_depth` from actual focus minutes with low slippage; `recovery` from a gap since the last proof day or a hard day.
- Days after today are emitted blank (no fronts, no quality flags).
- The clock is the user's: `today` and the planner-slot window resolve through `app.core.time` (`today` / `day_bounds`) rather than UTC, so day boundaries follow the user's timezone (ADR-0008).
- Cross-domain reads: goals (`Goal`, `GoalProgress`), tasks (completed `Task` linked to fronts), planner (`TimeBlock` with status `planned`), and the mental domain's `get_focus_dashboard`.
- `strength`/`icon` mapping is a keyword heuristic over `category` + `name` (`_goal_icon`), not stored.

## Frontend

- `frontend/src/pages/Progress.tsx` (route `/progress`), `frontend/src/api/progress.ts`, `frontend/src/types/progress.ts`.
- Components: `ProgressTransformationCalendar.tsx`, `ProgressSidePanel.tsx`; helpers in `frontend/src/lib/progressCalendar.ts`.
- Effect token: `progress:transformation-calendar` (`frontend/src/lib/effects.ts`); a task write (a commitment tick) also invalidates it, so the day detail cannot disagree with Today.

## Tests

- `backend/tests/domains/test_progress_calendar.py` — empty state, future-day blanking, parent-goal selection and evidence, the additive commitments block.
- Commitments contract lives in `backend/tests/domains/test_goal_commitments.py`.
