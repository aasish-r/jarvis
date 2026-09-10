# Task notifications for reminders and due dates — Build plan

**Design:** `docs/product/specs/2026-09-11-task-notifications-design.md`
**Mockup:** `docs/product/mockups/2026-09-11-task-notifications-flow.html`

## 1. Derive reminder targets and schedule them

Files: `backend/app/domains/tasks/service.py`, `backend/app/domains/notifications/service.py` (reused `schedule`/`cancel_by_ref`), focused tests.

Goal: make pending task reminders exactly match a task's current schedule/due state.

- Add `TASK_REMINDER_KINDS = ("task_reminder", "task_due")` and `DUE_REMINDER_HOUR = 9`.
- Add `_task_reminder_targets(db, task)` returning the warranted kind to UTC send time: nothing for `done`/`skipped`/`pending_review`, one `task_reminder` when `scheduled_date` and `scheduled_time` are set, otherwise one `task_due` at 09:00 local when `due_date` is set. Interpret local times with `_user_tz` and convert to UTC.
- Add `sync_task_notifications(db, task, *, now=None)`. Compute targets, keep only those strictly after `now`, cancel inactive kinds with `cancel_by_ref`, and upsert active kinds with `schedule` using `ref_id=task.id`, the task title, the fixed body, and `deep_link=f"/tasks?task_id={task.id}"`.
- Call `sync_task_notifications` from create, update, schedule, start, complete, skip, defer, and delete. `delete_task` cancels both kinds directly before deletion.

Checks: scheduled time creates a reminder at the local time converted to UTC; due date without time creates a 09:00 local nudge; `scheduled_time` wins over `due_date`; reschedule updates the same row id; complete/defer-away/delete cancel; past times create nothing; `pending_review` creates nothing.

Test command: `cd backend && uv run pytest tests/domains/test_task_notifications.py -v`

## 2. Sync approved AI-extracted tasks

Files: `backend/app/domains/suggestions/service.py`.

Goal: reminders are created when an AI-extracted task suggestion is approved/materialized.

- In `_materialize_task`, flush after adding the `Task`, then import and call `sync_task_notifications(db, task)` so a task created with `scheduled_date`/`scheduled_time` or `due_date` gets its reminder at materialization.

Checks: existing suggestion materialization tests still pass; a materialized scheduled task yields one `task_reminder` and a materialized due-only task yields one `task_due`.

Test command: `cd backend && uv run pytest tests/domains/test_task_notifications.py tests/domains/test_suggestions.py -v`

## 3. Channels and clients (unchanged paths)

Files: reuses `backend/app/domains/notifications/{dispatch,channels/*}.py`, Android notification rendering.

Goal: deliver the two kinds through existing Web Push/FCM without new actions or surfaces.

- No dispatcher or channel changes required; the new kinds flow through the existing minute-tick dispatch.
- Confirm Android renders `task_reminder` and `task_due` as generic title/body notifications with no Snooze/Cancel actions.
- Confirm Bell inbox and Telegram mirroring remain unchanged for these kinds.

Checks: payload compatibility for the two new kinds; deep link opens `/tasks?task_id=<id>`.

## 4. Verification and release

- Backend focused tests, then `cd backend && uv run ruff check . && uv run ruff format .`.
- Frontend lint as applicable: `cd frontend && npm run lint`.
- Authenticated local browser check: create a scheduled task and a due-only task, confirm one row per task with the correct kind and UTC `send_at`, reschedule and confirm the same row updates, complete/delete and confirm cancellation.
- Verify dispatch with configured Web Push/FCM credentials separately from local unit evidence; Android shows a generic notification for each kind.
- Commit only scoped files, push, inspect the exact new-SHA CI run, and report CI/deploy/browser/device evidence separately.
