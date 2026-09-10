# Task notifications for reminders and due dates — Design

## Intent

Close the loop on scheduled and due tasks without adding a new delivery path. When a task carries an explicit `scheduled_date` and `scheduled_time`, Jarvis sends exactly one reminder at that local moment. When a task carries only a `due_date`, Jarvis sends one morning nudge at 09:00 local on the due date. Reminders ride the existing notifications table, the minute-tick APScheduler dispatch, and the Web Push/FCM channels; Android already renders the resulting notifications.

## User flow

1. Creating or editing a task with a `scheduled_date` and `scheduled_time` silently schedules one `task_reminder` at that local date/time, interpreted in the user's IANA timezone and stored/dispatched in UTC. The user is never notified at edit time.
2. Creating or editing a task with a `due_date` but no `scheduled_time` silently schedules one `task_due` at 09:00 local on the due date.
3. An explicit `scheduled_time` always wins: a task never holds both kinds, and `task_reminder` takes precedence over `task_due`.
4. Completing, skipping, starting, deferring, unscheduling, or deleting a task silently upserts or cancels its pending reminder. Tasks in `done`, `skipped`, or `pending_review` hold no reminder.
5. When the send time arrives, the minute-tick dispatcher delivers the row through Web Push and FCM. Tapping it opens `/tasks?task_id=<id>`.

## Surfaces

- **Backend:** `sync_task_notifications` (in `backend/app/domains/tasks/service.py`) is the single scheduling helper. It derives the warranted kind and UTC send time, then upserts or cancels stable rows.
- **Web:** Web Push renders the notification title and body with no Snooze/Cancel actions; the deep link opens the Tasks page at the referenced task.
- **Android:** renders the new kinds as generic notifications (title/body only, no action buttons), matching how planner slot notifications appear.
- **Bell and Telegram:** unchanged. Task reminders are push/FCM and Web Push only; they are not mirrored into the in-app Bell inbox or Telegram.

## Data and API

- Reuse `notifications.Notification` with stable `(user_id, kind, ref_id)` rows keyed by task id. Kinds: `task_reminder` and `task_due`. Upsert/cancel is silent.
- `task_reminder` body: "Your scheduled task starts now." `task_due` body: "This task is due today." Title is the task title.
- Deep link: `/tasks?task_id=<id>`.
- Constants live in `backend/app/domains/tasks/service.py`: `TASK_REMINDER_KINDS = ("task_reminder", "task_due")` and `DUE_REMINDER_HOUR = 9`.
- Target derivation (in `_task_reminder_targets`): if status is `done`, `skipped`, or `pending_review`, return nothing; else if `scheduled_date` and `scheduled_time` are both set, one `task_reminder`; else if `due_date` is set, one `task_due` at `DUE_REMINDER_HOUR`.
- `sync_task_notifications` is called on task create, update, schedule, start, complete, skip, defer, and delete, and from `_materialize_task` when an AI-extracted task suggestion is approved/materialized (which flushes first so the task id exists).
- No new API endpoints. Reminders are derived from existing task mutations; the notification table, dispatcher, and channels are reused as-is.

## Non-goals

- No new API endpoints, no new notification vendor, no new mobile application.
- No Snooze/Cancel actions on task notifications.
- No reminders for tasks without a `scheduled_time` or `due_date`.
- No Bell inbox or Telegram mirroring for task reminders.
- No separate notification-history table and no change to task state as the source of truth.

## Validation and errors

- Never schedule a send time in the past. A target at or before `now` is treated as inactive and gets no reminder (a task scheduled fewer than 0 minutes ahead gets no reminder; a due date already past 09:00 local gets none).
- Tasks in `done`, `skipped`, or `pending_review` produce no target, and any pending rows for those kinds are cancelled when the task enters that state, is unscheduled, or is deleted.
- Rows are idempotent through the stable `(user_id, kind, ref_id)` key; re-syncing updates `send_at`, payload, and deep link in place.
- Dispatch remains restart-safe through the existing minute scheduler. A channel failure does not prevent delivery to another channel.

## Acceptance criteria

- A task with both `scheduled_date` and `scheduled_time` yields exactly one `task_reminder` at that local date/time, stored and dispatched in UTC.
- A task with a `due_date` and no `scheduled_time` yields exactly one `task_due` at 09:00 local on the due date.
- A task with both `scheduled_time` and `due_date` yields only `task_reminder`.
- Rescheduling updates the existing row in place (same id, new `send_at`).
- Completing, skipping, unscheduling, deferring away, or deleting a task cancels its pending rows.
- A past target produces no row.
- A `pending_review` task produces no row.
- Android and Web Push deliver both kinds as generic title/body notifications; the deep link resolves to `/tasks?task_id=<id>`.
