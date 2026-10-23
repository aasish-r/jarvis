# Planner domain

Owns the day plan: scheduled **slots** (time blocks), recurring **slot series**, focus sessions, and session feedback. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `TimeBlock` (a materialized occurrence), `SlotSeries` (a recurrence rule), `SessionFeedback`; M:N `time_block_tasks`.
- `schemas.py` — request/response models (`DayPlan`, `TimeBlockOut`, `MomentumOut`, …).
- `service.py` — all behavior: slot CRUD, completion, focus sessions, momentum, snooze/cancel, notification scheduling.
- `recurrence.py` — recurrence rule math and lazy materialization (`ensure_series_materialized`, `mask_from_weekdays`).
- `compute_day.py` — assembles the `DayPlan` for a date.
- `router.py` — HTTP surface, mounted at `/api/planner`.
- `validator.py` — plan-validation rules.

## Model and invariants

- `TimeBlock.status` ∈ `planned | in_progress | done | missed | cancelled`.
- At most one `in_progress` block per user (partial unique index `uq_time_blocks_user_in_progress`).
- Series occurrences are unique per `(series_id, starts_at)` (`uq_time_blocks_series_start`).
- Recurring slots are a `SlotSeries` plus per-occurrence exceptions. `scope` is `this | following | all`; occurrences are ordinary `time_blocks` materialized lazily and tracked by `materialized_through`.
- **Recurring slots do not link tasks in v1** (see `frontend/src/components/SlotFormFields.tsx`).
- Completion is **witness-first**: gold fill + one witness line, momentum on Progress only. No streaks, points, or currency. See `docs/adr/0006-witness-first-momentum.md`.
- Focus sessions are `TimeBlock`s with `block_type="focus"`. `start_focus_session` opens the one running session (`in_progress`, no end); `finish_focus_session` stamps its end and marks it `done`. `create_focus_session` creates one from a duration and/or window: a window that has already ended (within a minute of now) is recorded `done` — "a 1 hour focus session ending now" — while a later window is `planned`. A supplied duration must agree with a supplied window; durations are 1–1440 minutes. The Assistant reaches this through `planner.create_focus_session`.
- The auto-miss sweep's guess can be overruled: `mark_missed_session_done` writes the user's `done` over a `missed` block (#207), while `mark_session_done` still accepts only `planned`. The sweep itself never dispositions.
- The only automatic prompt is the end-of-slot check-in (#209): `sync_slot_notifications` schedules exactly one push per **planned** `focus`/`task` block at `ends_at + CHECKIN_GRACE_MINUTES` (10) — `focus_checkin` for focus, `task_checkin` for task — deep-linking to `/planner?slot_id=<id>&action=resolve`, which opens the resolution sheet. Done, cancelled, moved, dispositioned and `in_progress` blocks carry none; lead/start reminders are unchanged.
- PATCH updates are restricted to `_UPDATABLE_FIELDS` (title, starts_at, ends_at, block_type, effort_category, notes).
- Day bucketing goes through the user-local clock (`app.core.time`); slot writes declare `dayPlan` / `momentum` / `tasks` effects through `write_effect(EffectResource.*)`; guideline evaluation and learning extraction build their client with `get_llm_client()`.
- Undo crosses the same domain seam as the forward write: `restore_slot` applies a captured slot snapshot through `update_slot` for its restorable fields (plus status/cancellation/series directly) and then resyncs reminders and declares the day/momentum Effects; `restore_session` restores a session's status + feedback and resyncs reminders and declares day/momentum. The hidden `planner.restore_slot` / `planner.restore_session` capabilities are thin adapters over them.
- The session-resolution payload (`build_session_resolution_payload`, `app/ai/capabilities/planner.py`) includes each slot's `tasks` (id + title) so the check-in screen can list them (#141).

## Endpoints (`/api/planner`)

- `GET /day` — full `DayPlan` for a date (defaults to the user's today). The `unscheduled_tasks` rail is the tasks domain's read (`tasks.service.plannable_tasks`): the planner contributes only which tasks are already attached to the day's planned blocks (`exclude_ids`), so it never duplicates the "what does this day owe?" predicate (ADR-0020).
- `POST/PATCH/DELETE /slots[/{id}]` — create, update, cancel a committed slot. `DELETE` takes `scope`.
- `POST/REST /slots/{id}/complete` and `/uncomplete` — completion lifecycle; returns summary, today's counts, milestone.
- `POST /slots/{id}/snooze` and `/cancel` — action endpoints used by notifications and chat.
- `GET /momentum` — Progress-page momentum.
- `POST /focus-sessions/start` and `/focus-sessions/{id}/finish` — focus sessions (409 if one is already running).
- `POST /sessions/{id}/done|missed|feedback`, `PATCH/DELETE /sessions/{id}/feedback`, `GET /sessions/{id}/feedback`.
- `POST /ai-plan` and `/ai-plan/feedback` — AI day-plan generation (returns 200 even on generation failure) and accept/reject/modify logging. **Committed blocks go through the slot endpoints, separate from the AI proposal accept/reject flow.**
- Device-scoped (`/device/*`) endpoints for the wellbeing app, authenticated with `get_device_from_token` and scoped to `device.user_id`:
  - `GET /device/today` — today's slots (with `life_area` and attached `tasks`).
  - `GET /device/tasks` — the tasks the day still owes the Today tab, each carrying its life area. `list_due_tasks` is a thin wrapper over the tasks domain's `plannable_tasks`, so it shares the web rail's predicate and order. **Threshold parity:** the web semantics are canonical and half-open (`due_date < today`, `scheduled_date < today`), so a task scheduled *for today* is no longer listed here (the device read used to use `<=`); a task due today that is still unscheduled confirmed/pending-review remains listed.
  - `POST /device/tasks` — create a task from the Today tab's "+ Add task" through the tasks domain's `apply_task_action` create seam; the dispatcher owns the `confirmed`/`scheduled` status default, so this route mirrors the JWT create route.
  - `POST /device/slots/{id}/complete` — mark a slot done with the same completion summary as the JWT route, **without appending a Conversation message**.
  - `POST /device/slots/{id}/snooze|cancel|feedback` — the notification/chat action endpoints.

## Board handoff (`planner.plan_day`)

The whiteboard's **Put today on the calendar** invokes the `planner.plan_day`
Capability (not an HTTP route) with `{date, task_ids}`. `PlanDayInput.task_ids`
is optional and ordered: when present, it narrows the day's candidate tasks to
those owned ids (tasks already attached to a planned block are skipped, tasks
scheduled today are included because the caller names them), sets
`DayPlan.unscheduled_tasks` in that order and records
`DayPlan.preferred_task_order`, which `app/ai/day_planner.py::_build_base_prompt`
uses as the user's suggested sequence instead of its weekday priority sort.
Both entry points share the one helper: `app/domains/planner/handoff.py::
select_tasks_in_order(db, user_id, day_plan, task_ids)` (the Capability and the
REST route call it, so they cannot drift). `POST /api/planner/ai-plan` accepts the
same optional ordered `task_ids` in `AiPlanRequest` and applies the selection to
its computed `DayPlan` before `generate_from_db`; absent `task_ids` the planner
behaves exactly as before. Both are reads: they propose blocks and write no slot;
confirming the proposal goes through the ordinary per-block slot actions.

## Frontend

- `frontend/src/pages/Planner.tsx` (route `/planner`), `api/planner.ts`, `types/planner.ts`, `hooks/useDayPlan.ts`, `hooks/usePlannerSlots.ts`.
- Registered View Components: `planner.dayPlan` (Pane) and `planner.dayCalendar` (Workspace).
- Time grid is **48px per 30-minute row** (96px/hour); 15-minute blocks render at 24px and must not be visually clamped to 30 minutes (`TimeGrid.tsx`, `PaneDayGrid.tsx`, `ResizeHandle.tsx`).
- A Pane may mount its own `DndContext`; the day-calendar Pane supports move/resize.

## Tests

- Backend: `backend/tests/domains/test_planner_*.py`, `backend/tests/test_planner_*.py`, `backend/tests/test_day_planner.py`. `test_planner_compute_day.py` pins the rail (soft-delete exclusion, ordering) and `test_planner_device_routes.py` pins web/device parity through the shared day read.
- Frontend: `frontend/src/__tests__/pages/Planner.test.tsx`, `__tests__/hooks/usePlannerSlots.test.tsx`, `__tests__/lib/plannerSlots.test.ts`, `__tests__/components/PlannerDistractionOverlay.test.tsx`.
