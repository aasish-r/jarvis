# Notifications domain

Owns scheduled notification records, the delivery channels that carry them (Web Push, FCM), and the in-app bell inbox. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Notification`, `NotificationChannel`; `CHANNEL_KINDS = web_push | fcm`, `NOTIFICATION_STATUSES = pending | sent | failed | cancelled`.
- `schemas.py` — `InAppNotification`, `NotificationChannelOut`, `EnrollChannelIn`, `VapidPublicKeyOut`.
- `service.py` — `schedule` / `cancel_by_ref` / `send_now`, inbox read/dismiss, channel enrollment, weekly/next-day creators.
- `dispatch.py` — `dispatch_due()`: sends pending due notifications to a user's channels.
- `channels/web_push.py`, `channels/fcm.py` — transport senders; Web Push raises `SubscriptionExpired` on 404/410.
- `router.py` — HTTP surface, mounted at `/api/notifications`.

## Model and invariants

- `Notification.status ∈ pending | sent | failed | cancelled` (default `pending`).
- Unique `(user_id, kind, ref_id)` (`uq_notifications_user_kind_ref`): replaying `schedule` for the same `ref_id` rewrites the row and resets it to `pending`, rather than inserting a duplicate. `ref_id` may be null.
- `NotificationChannel` unique `(user_id, token)` (`uq_notification_channels_user_token`); re-enrolling the same token updates `kind`/`platform`.
- The in-app inbox exposes only kinds `weekly_reflection_ready` and `next_day_plan`; all other kinds are push-only.
- `_payload()` rejects empty title or body.

## Endpoints (`/api/notifications`)

- `GET /inbox` — undismissed in-app notifications, newest first.
- `POST /{notification_id}/read` and `/dismiss` — mark read/dismiss; 404 when not the caller's or not one of the two inbox kinds. Both emit the `notifications` effect. Dismiss is idempotent: an already-dismissed item returns 200 (and the effect), so a stale second view can still clear it. The web bell keeps an item removed on a 404 and refetches the inbox after any failed dismiss.
- `POST /enroll`, `GET /channels`, `DELETE /channels/{channel_id}`, `GET /vapid-public-key` — channel management. Enroll/remove emit `notifications`.
- `POST /device/enroll` — FCM-only (422 for `web_push`), authed by device token via wellbeing's `get_device_from_token`.

## Behavior and gotchas

- `create_weekly_ready` and `create_next_day_plan_ready` are coach-initiated contact, so they consult the user's global push level through `settings.service.may_initiate` (#170): below level 2 and 3 respectively they return `None` and write no row. The two in-app inbox kinds are therefore empty for a level-1 user.
- **Renewal prompts** (`finance_renewal`, #521) are owner-declared reminders too: the Bill's `renewal_prompt` setting is the consent, so they are not gated by the push level and add no `Initiation` class. The daily finance job (`finance/renewal.py`) schedules one row per (Bill, cycle) (`ref_id` `<bill_id>:<cycle>`, deep link `/money`, send now) through `schedule`, so the dispatcher sends it to the existing channels like a task reminder; a `finance_renewal` bell suggestion rides beside it (suggestions README). Answering or retiring the prompt cancels a still-pending row by ref. Push-only: not an in-app inbox kind.
- Task reminders (`task_reminder`, `task_due`), planner reminders (`slot_lead`, `slot_start`) and the end-of-slot check-in (`focus_checkin`) are user-configured reminders, not coach agenda, so push level does not gate them. The retired `task_checkin` kind is not scheduled any more; a pending legacy row is still cancelled by ref.
- `dispatch_due()` runs every minute (`core/scheduler.py`), selects `pending` with `send_at <= now`, sends to all of the user's channels concurrently, and marks `sent` only if at least one channel succeeded, else `failed`. A row whose `send_at` is more than `STALE_GRACE` (15 minutes) in the past is not sent but marked `cancelled` (a late reminder is worse than none). `schedule()` on an existing row also clears `dismissed_at`, so a rescheduled item reappears in the bell; `INBOX_KINDS` is the one inbox-kind set used by list, read and dismiss; `create_weekly_ready` goes through `schedule()`.
- `create_next_day_plan_ready` hard-deletes the user's earlier `next_day_plan` rows that were never opened (`read_at IS NULL`) when it creates a new day's reminder, so the bell keeps at most one stale reminder — and only if the user opened it. Opened items persist; other kinds are untouched.
- Web Push 404/410 deletes the stale channel row during dispatch.
- Producers in other domains call `schedule` / `cancel_by_ref` by `ref_id`: planner (`slot_lead`, `slot_start`, `focus_checkin`; the retired `task_checkin` is only in the cancellation set), tasks (`TASK_REMINDER_KINDS`), and the scheduler (`weekly_reflection_ready`, `next_day_plan`). The planner kinds deep-link to `/planner?slot_id=<id>`: lead/start for snooze/cancel, and the check-in with `&action=resolve`, which scrolls to and highlights the block so its own tick/cancel gestures are the resolution (#209); the web service worker passes `action=resolve` through unchanged.
- The check-in is the only automatic end-of-slot prompt (#209): `sync_slot_notifications` schedules exactly one `focus_checkin` per **planned** focus block at `ends_at + 10 minutes` (`CHECKIN_GRACE_MINUTES`). A block that is done, cancelled or `in_progress` carries none, meeting blocks and all-day tasks get none, and the block's own tick/cancel gesture cancels a pending check-in (`cancel_by_ref`). `focus_checkin` keeps its kind because Android routes it to its native check-in; the retired `task_checkin` kind (no new rows) is still cancelled so a pending legacy row cannot fire.

- **`focus_window`** (#557) is a silent sync, not contact: when the planner starts a focus session (not when it resumes the running one) or moves an `in_progress` block out of `in_progress` (finish, undo, cancel, restore), it calls `send_focus_window` (`ref_id` = block id, send now). The Android pause watcher can only be started on a high-priority FCM message, and a session started or finished on the web sends no other push, so the phone would otherwise pause late or keep pausing. `dispatch_due` sends it **only to FCM channels** (a browser would show it; `channels/fcm.py` sends it data-only, high priority, and the app shows nothing). A user with no FCM channel gets the row `cancelled` (nothing to wake; not a failure). It is not gated by push level or any reminder setting and is not an inbox kind.

## Frontend

- `frontend/src/api/notifications.ts`, `hooks/useNotificationInbox.ts`, `hooks/useWebPush.ts`, `components/BellDropdown.tsx`, `BellCard.tsx`, `WeeklyReflectionBellItem.tsx`, `components/NotificationsPanel.tsx` (Settings).
- Effect mapping: `notifications` → `notificationInbox` and `notifications.channels` (`lib/effects.ts`).

## Tests

- `backend/tests/domains/test_notifications_service.py`, `test_notifications_router.py`, `test_notifications_inbox.py`, `test_notifications_dispatch.py`, `test_notifications_channels.py`; push-level gating: `backend/tests/test_push_level.py`.
- Producers: `backend/tests/domains/test_planner_slot_notifications.py`, `test_task_notifications.py`, `test_finance_renewal.py` (renewal prompts: not gated by push level, delivered through `dispatch_due`).
- Frontend: `frontend/src/__tests__/hooks/useNotificationInbox.test.tsx`, `__tests__/components/BellDropdown.test.tsx`, `__tests__/BellCard.test.tsx`.
