# Tasks domain

Owns the user's tasks: their lifecycle (`pending_review` → `confirmed` → `scheduled` → `in_progress` → `done`/`skipped`), deferral, ordering, reminders, and the per-task transition log. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Task`; reference-number assignment and the `(user_id, reference_number)` uniqueness.
- `schemas.py` — `TaskFilter` (the one declarative task predicate every read consumes), `TaskCreate`, `TaskUpdate`, `TaskResponse`, and the board/parse/plan-week/insight payloads.
- `service.py` — lifecycle, ranking/reorder, backlog/board/week queries, reminder sync, Effects.
- `service.py::plannable_tasks` — the one answer to "which tasks does this local day owe the user?" (see below). It owns the soft-delete/completed exclusions, the OR-shaped day predicate, the canonical ordering, and the `exclude_ids` / `TaskFilter` narrowing.
- `events_models.py` / `events_service.py` — `TaskEvent` status-transition log and deferral stats.
- `actions.py` — the single `apply_task_action` dispatcher every task write path (REST/JWT, device, Capability, suggestion materializer) goes through; it owns the writable-field allowlist, date coercion, the create status default, the done-stamp, and the create/update/start/complete/skip/defer/schedule/reorder/comment/delete handlers, and writes an `AiAuditLog` row for AI callers.
- `service.py` also exposes the bulk seam the Capabilities call: `list_matching_tasks` / `count_matching_tasks` resolve a `TaskFilter` to rows, and `complete_tasks` / `update_tasks` / `reschedule_tasks` / `defer_tasks` / `delete_tasks` apply the single-task service function to each row in one transaction.
- `service.py::restore_task` is the inverse write: it sets a captured snapshot and then runs the same obligations as `update_task` (status-transition log, `sync_task_notifications`, the `tasks` Effect). The hidden `tasks.restore` / `tasks.restore_batch` capabilities are thin adapters over it.
- `router.py` — HTTP surface, mounted at `/api/tasks`.

## Model and invariants

- `Task` fields include `priority` (1–5), `life_area` (`work | personal`), `status`, `due_date`, `scheduled_date`/`scheduled_time`, `estimated_minutes`, `effort_level`/`effort_category`, `completed_at`, `deleted_at`, `deferred_count`, `sort_rank`.
- `(user_id, reference_number)` is unique; reference numbers start at 1000 per user and are assigned on first flush.
- `sort_rank` orders tasks within a `(user_id, priority)` band; new tasks append at the bottom (`RANK_STRIDE = 1024`).
- `life_area` is inferred from an owned `goal_id` when not supplied; a supplied `goal_id` is validated as owned by the user.
- `source_id` (FK to `input_sources`) traces the task to its originating input — legacy extraction provenance.
- Create defaults `status` to `scheduled` when `scheduled_date` is set, else `confirmed`. The create dispatcher (`apply_task_action` → `_handle_create`) owns this default, so REST/JWT, device, Capability, and suggestion-materializer creates agree; `pending_review` still exists for staged/legacy rows.
- Reminders: `scheduled_date` + `scheduled_time` yields one `task_reminder`; otherwise `due_date` yields `task_due` at 09:00 local. `done`, `skipped`, `pending_review` never remind.
- Entering `done` sets `completed_at`; leaving it clears it. Deferring increments `deferred_count`.

## Endpoints (`/api/tasks`)

- `GET ""` — list, `status=open` (everything but `done`) or `status=<value>`. Passing `completed_on=YYYY-MM-DD` switches it to a single local day's completed tasks (the calendar's day-detail read; the other list params are ignored).
- `GET /week`, `GET /backlog`, `GET /board` — weekly, backlog, and board-bucket reads (board window 30 days from the user's local today).
- `GET /completed` — tasks the user completed on one local day (`completed_on=YYYY-MM-DD`) or across an inclusive local day range (`start`/`end`), oldest first; excludes soft-deleted rows. Each task carries `goal_name` (null when it has no goal) for the calendar's day detail.
- All four GET reads accept the same narrowing query params: `priority=1..5`, `life_area=work|personal`, `goal_id=<id>`, `due_after=<date>` (inclusive), `due_before=<date>` (exclusive), `created_after=<date>` (inclusive), `created_before=<date>` (exclusive), `scheduled_after=<date>` (inclusive), `scheduled_before=<date>` (exclusive), `unscheduled=true`, and `q=<free text>` (case-insensitive title/description match; `unscheduled` means `scheduled_date IS NULL`). Only the list route takes `status`.
- All four GET reads return an `X-Total-Count` header: the size of the view before the narrowing predicates are applied. `status` scopes the view (the UI always lists with `status=open`), so it is honoured; every other `TaskFilter` field is cleared for the count, so the UI can render "Showing X of Y" and clearing a filter reveals the rest.
- `POST ""`, `PATCH/DELETE /{task_id}` — CRUD; `DELETE` soft-deletes and cancels pending reminders (see below).
- `PATCH /{task_id}/schedule`, `POST /{task_id}/start|complete|skip|defer` — lifecycle transitions; each logs a `TaskEvent`.
- `POST /{task_id}/reorder` — move next to a neighbour (exactly one of `before_task_id`/`after_task_id`), auto-promoting to the neighbour's priority band.
- `GET /{task_id}/events` — transition history.
- `POST /parse`, `POST /plan-week`, `GET /insights` — AI parsing, week planning, and insights. `/parse` and `/filter/parse` go through `get_llm_client()`; only `/filter/parse` writes an `AiAuditLog` (`task_filter_parse`).
- `POST /filter/parse` — `{ "text": str }` → the shared `TaskFilter` (ADR-0024); the deterministic post-pass resolves owned goal names, drops hallucinated ids, and anchors relative dates to the user-local clock (`app.core.time`). An uninterpretable sentence falls back to `query=text`.
- The Android Today tab reaches a small task slice through the planner's device surface (`/api/planner/device/tasks`, ADR-0029 + #141): `GET` lists the tasks the day still owes through `plannable_tasks` (the same read behind the web planner's unscheduled rail), `POST` creates one through this domain's `apply_task_action` create seam. Both are authenticated by device token and scoped to `device.user_id`; they do not use the JWT-only routes above.

## Behavior and gotchas

- `plannable_tasks(db, user_id, day, *, exclude_ids=(), filters=None)` is the **one** answer to "which tasks does this local day owe the user?". It excludes soft-deleted (`_tasks_query`) and completed rows, applies the OR-shaped day predicate — still unscheduled and `pending_review`/`confirmed`, **or** `due_date < day`, **or** `scheduled_date < day` — and orders by priority, soonest due (undated last), then `sort_rank`. Both thresholds are half-open (`<`), so a task due or scheduled *today* is today's plan, not something today owes. The web planner's `GET /api/planner/day` unscheduled rail and the Android `GET /api/planner/device/tasks` both call it; the planner passes the tasks already attached to its grid as `exclude_ids`.
- The day predicate is a deliberate **ADR-0024 exception**: its OR shape cannot be expressed as a `TaskFilter`, so it is a documented named read rather than a filter field. `filters` still composes the shared `TaskFilter` on top when a caller needs narrowing, and `exclude_ids` is an exclusion set (not a predicate). Do not re-write the OR in another module or read: the planner must not duplicate it, and `_plannable_day_predicate` is its only definition.
- `TaskFilter` is the single predicate: `service._apply_task_filter` is the one place its fields become SQL, so a new field is honoured by every read and by the `tasks.list` capability at once. `list_tasks` still accepts the legacy `status`/`priority` kwargs (back-compat) and coerces them into a `TaskFilter`. Goal filtering is plain equality within the user-scoped query, so an unknown `goal_id` matches nothing rather than raising; the due, created, and scheduled windows are half-open (`after <= field < before`). `ids` composes with the other predicates and an explicit empty list matches nothing — the View Components' bulk actions pass their selection as `ids`.
- Every mutation declares the `tasks` Effect through the typed seam (`write_effect(EffectResource.tasks)`). REST and Capability writes dispatch with `record_audit=False`; AI dispatches write an `AiAuditLog`.
- Reads that bucket by the user's day (backlog, board window) resolve it through `app.core.time`; AI parse/plan-week build their client with `get_llm_client()`.
- Deletion is soft (ADR-0023): `delete_task` stamps `deleted_at` and cancels reminders instead of removing the row. The exclusion lives in the base `_tasks_query` (and `get_task`), never in `_apply_task_filter`, so no filter value can resurrect a deleted task. The hidden `tasks.restore_deleted` capability clears `deleted_at` on a batch of owned ids and reschedules reminders; `tasks.delete`'s and `tasks.bulk_delete`'s `UndoSpec`s point at it. `purge_deleted_tasks` hard-deletes rows whose `deleted_at` is more than 30 days old, delegating the foreign-key-ordered child deletes to the core-owned retention seam (`app.core.purge`, ADR-0025); the `purge_deleted_tasks` scheduler job runs it daily at 04:15 process-local time (the scheduler sets no timezone).
- Bulk Capabilities take the same `TaskFilter`: `tasks.bulk_delete` (destructive; stages one `PendingAction` whose summary carries the match count and criteria, and reports an empty match instead of staging) and the auto-applied `tasks.bulk_complete` / `tasks.bulk_update` / `tasks.bulk_reschedule` / `tasks.bulk_defer`, each returning one batch undo to the hidden `tasks.restore_batch` (which restores a list of captured snapshots via `app.ai.serialization`). The View Components pass their selection as `{"ids": [...]}`. `tasks.bulk_update` takes explicit `set_*` target fields (`set_priority`, `set_life_area`, `set_due_date`, `set_title`, `set_description`, `set_estimated_minutes`) plus `clear_fields`; every inherited `TaskFilter` field remains a pure match predicate, so "set every priority-1 task to personal" matches priority 1 rather than the value written.
- `create_task`/`update_task`/`restore_task` call `sync_task_notifications`: pending reminders are cancelled and rescheduled to exactly match current state. Because `restore_task` shares `update_task`'s obligations, undoing an update resyncs reminders and declares the same `tasks` Effect as the forward write.
- `actions.py` accepts only `_WRITE_FIELDS` on create/update; unknown keys are dropped so payloads are reusable across callers. `_handle_create` is the one create seam: it applies the status default and derives `completed_at` for a `done` create through `service.completed_at_for_status`, the same rule `update_task`/`restore_task` use.
- `has_committed_block` is defined but currently has no callers in `backend/app`.
- `TaskEvent` is distinct from the `events` domain's `GenericEvent`; do not confuse the two.

## Frontend

- `pages/Tasks.tsx`, `api/tasks.ts`, `types/tasks.ts`, `hooks/useBoardTasks.ts`, `useWeekTasks.ts`, `useBacklog.ts`, `useOpenTasks.ts`, `useScheduleTask.ts`, `usePlanWeek.ts`, `useInsights.ts`.
- Registered View Components: `tasks.list`, `tasks.board`, `tasks.backlog`, `tasks.today`; their actions map to `tasks.*` Capabilities.
- `updateGoalStatus` lives in `api/tasks.ts` despite writing to `/goals`.

## Tests

- Backend: `backend/tests/domains/test_tasks.py`, `test_task_lifecycle.py`, `test_task_events.py`, `test_task_actions.py`, `test_task_action_materializer.py`, `test_task_notifications.py`, `test_task_comment_count.py`; `backend/tests/test_task_parser.py`.
- Frontend: `frontend/src/__tests__/pages/Tasks.test.tsx`, `TaskBoard.test.tsx`, `TaskCard.test.tsx`, `TaskDetailModal.test.tsx`, `TasksViewTabs.test.tsx`, `BoardCard.test.tsx`, `components/TaskLinkPicker.test.tsx`, `viewComponents/TaskListView.test.tsx`, `hooks/useOpenTasks.test.tsx`.
