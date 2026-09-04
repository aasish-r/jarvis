# Notifications Foundation

**Date:** 2026-07-03
**Status:** Approved design — foundation that unblocks Pieces 3 & 4
**Scope:** Foundation B of the focus & reality initiative. Establishes the channels, scheduling, and delivery primitives that the pre-session nudge (Piece 3) and post-session reflection ping (Piece 4) will use. Does not itself implement any user-facing notification content.

## Goal

Give Jarvis the ability to push a timed, one-way alert with a deep-link to two surfaces — the website (as a Chrome/macOS notification via Web Push) and the Android app (as a system notification via FCM) — triggered by the existing in-process scheduler. Everything else (what the notification says, when it fires, what tapping it opens) is owned by Pieces 3 & 4. This spec only builds the pipe.

## Decisions (locked during brainstorm)

| Decision | Choice | Why |
|---|---|---|
| Web channel | Web Push (service worker + VAPID + `pywebpush`) | Native Chrome/macOS notification, delivered even with the tab closed. The right primitive for "5 min before, on the laptop." |
| Android channel | FCM (Firebase Cloud Messaging) | Polling at a 15-min cadence cannot serve a "5 min before" reminder — the latency budget is smaller than the poll interval. FCM is the standard and the only correct choice for time-critical delivery. |
| Notification model | One-way alert + deep-link (option A) | The conversation/replan (Piece 3) lives in the app, not in the notification. Inline actions double the foundation work for one feature; deep-link is a strict subset that can grow action buttons later. |
| Trigger mechanism | APScheduler jobs | The `AsyncIOScheduler` in `core/scheduler.py` already runs in uvicorn's loop and follows the per-job factory pattern. No new scheduler infra. |

## Design Principle

> The foundation is a pipe, not a product.

This spec delivers: *schedule a one-way alert for time T → deliver to the user's enrolled devices → deep-link back into the app on tap.* It does not decide *what* to say, *when* to schedule, or *what* the deep-link opens. Those are Pieces 3 & 4, and they will call the primitives defined here.

## Non-Goals

- **No notification *content* or *timing logic* in this spec.** No pre-session nudge, no post-session ping, no dynamic replan. Those are Pieces 3 & 4.
- **No conversation / reply handling.** One-way only. Inbound replies (if ever wanted) are a later, separate addition.
- **No iOS / APNS.** Out of scope; the Android app is the only mobile client today.
- **No Telegram changes.** The existing Telegram bot is a separate channel untouched by this spec.
- **No email.** Out of scope.
- **No per-notification analytics / delivery receipts in v1.** Fire-and-forget; best-effort delivery, logged on failure.

## Architecture

```
                    ┌─────────────────────────────────────────────┐
   Pieces 3 & 4     │  NotificationService                         │
  (future) ───────► │  schedule(at, kind, payload, deep_link)      │
                    │  cancel(notification_id)                     │
                    │  send_now(kind, payload, deep_link)          │
                    └───────────────┬─────────────────────────────┘
                                    │ persists a Notification row
                                    ▼
                    ┌─────────────────────────────────────────────┐
                    │  APScheduler dispatch job (every minute)     │
                    │  finds due Notifications, fans out to channels│
                    └───────────────┬─────────────────────────────┘
                          ┌─────────┴─────────┐
                          ▼                   ▼
                ┌─────────────────┐   ┌──────────────────┐
                │ WebPushChannel  │   │ FCMChannel        │
                │ pywebpush →     │   │ firebase-admin →  │
                │ per-subscription │   │ per-device token  │
                └─────────────────┘   └──────────────────┘
```

### Why a dispatch job rather than per-notification APScheduler tasks

Each notification could be its own APScheduler `add_job(run_date=at)`. Instead, a single minute-tick job scans for due rows. Reasons:

1. **Survives restarts.** APScheduler's default jobstore is memory; in-memory `run_date` jobs vanish on a redeploy. A persisted `Notification` row with a `send_at` time survives restarts and is picked up by the next tick. This matters for Jarvis — a pre-session nudge scheduled for 10:55 must fire even if the server redeploys at 10:50.
2. **One retry/seam.** Failures, retries, and dedup live in one place (the dispatch loop + the row's `status`), not spread across individual jobs.
3. **Cheap.** A minute tick querying `WHERE send_at <= now AND status = 'pending'` on an indexed column is negligible for a single-user deployment.

## Data Model

New domain `backend/app/domains/notifications/`. Three tables:

### `notification_channels` — where the user is reachable

One row per *enrolled device/browser*. A user has one web-push row per browser they've granted permission in, and one FCM row per Android device paired.

```
notification_channels
├── id            str (uuid, pk)
├── user_id       str (fk users)
├── kind          str  ∈ { "web_push", "fcm" }
├── token         text  (web: the PushSubscription JSON; fcm: the device token)
├── platform      str  (nullable)   ← "chrome-mac", "android", etc. for display
├── created_at    datetime
├── last_used_at  datetime (nullable)
```

- **Unique per (user_id, token).** Re-enrolling a browser refreshes the row rather than duplicating.
- `token` is opaque to the notification domain: the channel implementation knows how to interpret it (web = parse the JSON for the endpoint + p256dh + auth keys; FCM = send as the registration token).

### `notifications` — the scheduled alerts

```
notifications
├── id          str (uuid, pk)
├── user_id     str (fk users)
├── kind        str  ← owned by Pieces 3 & 4, e.g. "pre_session_nudge", "post_session_ping"
├── payload     JSON  ← { title, body } ; deep_link is separate
├── deep_link   text  ← app-relative path, e.g. "/planner?session=abc"
├── send_at     datetime (indexed)
├── status      str  ∈ { "pending", "sent", "failed", "cancelled" }
├── ref_id      str  (nullable, indexed)  ← opaque id from the caller, e.g. the time_block_id
├── created_at  datetime
├── sent_at     datetime (nullable)
```

- **`ref_id`** lets Pieces 3 & 4 manage notifications tied to an entity (e.g. "cancel any pending `pre_session_nudge` for this block"). Indexed for that lookup.
- **`status`** is the dispatch state machine: `pending → sent | failed | cancelled`. `failed` rows are logged but not retried indefinitely (v1: one best-effort attempt per channel; see Dispatch).
- **`payload`** stores `title`/`body` (and room for future fields). Content is the caller's responsibility — this foundation validates only that they're present and non-empty.

## Backend

### `NotificationService` (`notifications/service.py`)

The only API Pieces 3 & 4 should need:

- `schedule(db, user_id, *, kind, title, body, deep_link, send_at, ref_id=None) -> Notification` — creates a `pending` row. If `ref_id` + `kind` matches an existing `pending` row, **replaces it** (upsert) so re-scheduling a session's nudge doesn't stack duplicates.
- `cancel_by_ref(db, user_id, kind, ref_id) -> int` — flips matching `pending` rows to `cancelled`. Returns count. Used when a session is deleted/rescheduled.
- `send_now(db, user_id, *, kind, title, body, deep_link) -> Notification` — bypasses the schedule; creates a row with `send_at = now` so the next dispatch tick (or an immediate dispatch) sends it.
- `enroll_channel(db, user_id, kind, token, platform=None)` / `list_channels(db, user_id)` / `remove_channel(db, user_id, channel_id)` — device/browser management.

All notification content (`title`, `body`) is the caller's responsibility; the service validates non-empty strings, nothing more.

### Dispatch job (`core/scheduler.py`)

A new APScheduler job, minute-tick, following the existing `_gcal_ping_job` pattern:

1. Query `notifications WHERE status='pending' AND send_at <= now()`.
2. For each due row, load the user's `notification_channels`.
3. Fan out to each channel implementation (best-effort, in parallel via `asyncio.gather`).
4. Mark `sent` if **at least one** channel succeeded; `failed` only if **all** channels failed. Record `sent_at`.
5. Swallow all exceptions per-row (`logger.exception`), never crash the loop — matches the existing job's discipline.

### Channels

`notifications/channels/web_push.py`:
- Uses `pywebpush` (new dependency) with the VAPID keypair from settings.
- `send(subscription_json, title, body, deep_link)` → constructs a JSON payload `{ title, body, url: deep_link }`, calls `webpush()`. Treats 404/410 (subscription expired) as a signal to **drop the channel** (delete the `notification_channels` row) — stale subscriptions must self-clean.

`notifications/channels/fcm.py`:
- Uses `firebase-admin` (new dependency), initialised once from a service-account JSON in settings.
- `send(token, title, body, deep_link)` → a `multicast`/`send` with a `Message(notification=Notification(...), data={"url": deep_link}, token=token)`. The Android app's `FirebaseMessagingService` receives the `data` and posts a local `Notification` with a PendingIntent to the deep-link.

### Settings & secrets (`core/config.py`)

New settings:
- `vapid_public_key`, `vapid_private_key`, `vapid_subject` (`mailto:` or URL) — Web Push identity.
- `fcm_credentials_json` — path to (or inline) the Firebase service-account JSON.

VAPID keys can be generated once with `pywebpush`'s helper; documented in the spec's rollout notes. FCM credentials come from the Firebase console. Both go in `.env`, never committed.

### Endpoints (`notifications/router.py`, mounted in `main.py`)

The user-facing surface for enrollment:

- `POST /api/notifications/enroll` — body `{ kind, token, platform? }`. Web: the frontend posts the `PushSubscription` JSON from `serviceWorkerRegistration.pushManager.subscribe()`. Android: the app posts its FCM token.
- `GET /api/notifications/channels` — list the user's enrolled devices (for a settings UI to manage them).
- `DELETE /api/notifications/channels/{id}` — revoke a device.
- `GET /api/notifications/vapid-public-key` — the frontend needs the public key to subscribe. (Public value; no auth concerns.)

Pieces 3 & 4 consume `NotificationService` directly (in-process), not via HTTP.

### Scheduler wiring

Add the dispatch job to `register_jobs()` alongside `gcal_ping`:
```python
scheduler.add_job(_dispatch_notifications, "cron", minute="*", ...)
```
`max_instances=1`, `coalesce=True`, `replace_existing=True` — same discipline as the existing job.

## Frontend

### Service worker (`frontend/public/sw.js`)

A minimal service worker that:
1. Listens for `push` events, parses the JSON payload, calls `self.registration.showNotification(title, { body, data: { url }, icon })`.
2. Listens for `notificationclick`, focuses an existing window to `data.url` or opens it (`clients.openClient`). This is the deep-link into the app.
3. Handles subscription-revocation gracefully (the backend will drop the channel on the next 410).

Registered on app load (`navigator.serviceWorker.register('/sw.js')`). **Vite note:** place the file in `public/` so it's served at the root scope (`/sw.js`), which is required for push across the origin.

### Permission & subscription flow

A small hook `useWebPush()` + a settings affordance ("Enable notifications on this device"):
1. `Notification.requestPermission()` — if denied, surface that and stop.
2. `serviceWorkerRegistration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: <VAPID public> })`.
3. POST the resulting `PushSubscription` JSON to `/api/notifications/enroll`.

Tone: ask once, in a user-initiated context (a settings toggle or a first-session prompt), never on page load. Browsers will refuse prompt-on-load.

## Android

The existing `mobile/android-wellbeing-app/` gains:
1. **Firebase Messaging dependency** in `build.gradle` (`com.google.firebase:firebase-messaging`).
2. A `FirebaseMessagingService` subclass that receives push `RemoteMessage`s, builds a `Notification` via `NotificationManager` (title/body from the notification payload), and wires a `PendingIntent` to open the app at the `url` data field. Registered in the manifest with an intent filter for `com.google.firebase.MESSAGING_EVENT`.
3. On app start (and after pairing), calls `FirebaseMessaging.getInstance().getToken()` and POSTs it to `/api/notifications/enroll` with `kind="fcm"`.
4. Permission: add `POST_NOTIFICATIONS` (Android 13+) runtime request.

The wellbeing-data-collection path is untouched — push is an additive, parallel capability on the same app.

## Acceptance Criteria

1. From a clean server start, enrolling a Chrome browser and an Android device yields two `notification_channels` rows; both appear in `GET /api/notifications/channels`.
2. `schedule(send_at = now + 2 min, title, body, deep_link)` produces a `pending` row; within one minute of `send_at`, a native Chrome notification appears on the enrolled Mac and an Android system notification appears on the enrolled device.
3. Tapping either notification opens the app at the `deep_link` URL.
4. Scheduling a second notification with the same `(kind, ref_id)` as a `pending` one replaces it (not duplicates).
5. `cancel_by_ref(kind, ref_id)` flips matching pending rows to `cancelled`; no notification fires.
6. A push to a stale/revoked web subscription (server returns 410) deletes that channel row; subsequent sends do not retry it.
7. Restarting the server after scheduling (but before `send_at`) does not lose the notification — it still fires at the appointed time.
8. A dispatch failure on one channel does not prevent delivery on another, and does not crash the scheduler.

## Dependencies & Sequencing

- **Independent of Pieces 1, 2, 5.** This foundation can be built in parallel with any of them.
- **Unblocks Pieces 3 & 4.** Both call `NotificationService.schedule(...)`.
- **New backend dependencies:** `pywebpush`, `firebase-admin`. Both are well-maintained and standard.
- **New mobile dependency:** `firebase-messaging`. Requires a Firebase project (console setup, not code) — the one piece of non-code work.
- **Requires VAPID keypair generation** (one-time, documented in rollout) and Firebase service-account JSON (console).

## Out of Scope — Pointers to Sibling Pieces

- **Piece 3 (pre-session nudge + dynamic replan)** will call `schedule(send_at = block.starts_at - 5min, kind="pre_session_nudge", ref_id=block.id)` and define the conversation UI the deep-link opens.
- **Piece 4 (post-session reflection ping)** will call `schedule(send_at = block.ends_at, kind="post_session_ping", ref_id=block.id)` to drive feedback capture (Piece 2).
- Neither is built here. This spec only guarantees the pipe works end-to-end with placeholder content.
