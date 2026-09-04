# Task Comments & Generic Telegram Task Actions — Design

**Date:** 2026-05-16
**Status:** Approved (brainstorming complete, ready for implementation plan)

## Summary

Add the ability to attach **comments** (text + images) to tasks, capturable from the web UI or Telegram. Generalize the Telegram pipeline so any message that targets an existing task — comment, complete, skip, defer, schedule — flows through one unified `task_action` extraction type, with a deterministic reply-to-task fast path.

`reopen` is intentionally deferred to a later release.

## Goals

- A task can hold an ordered thread of notes (text and/or images) that I can refer back to later.
- Capture works from the web app and from Telegram (reply or free-form).
- Telegram replies on a bot-sent task message can also mark done / skip / defer / schedule, not just comment.
- Free-form Telegram messages ("mark pick-up dry cleaning as done", "budget is only 10k for the redesign") are routed to the right task by the AI, with a disambiguation prompt if uncertain.
- Image bytes never traverse the FastAPI process — uploads go directly to GCS via signed URLs.

## Non-goals (v1)

- `reopen` action.
- Lightbox carousel — one image at a time.
- Image resizing / thumbnails on the server. The browser uses the original.
- Comments on entities other than tasks (goals, fitness logs, etc.).
- Public sharing or per-comment ACLs.

## Data Model

New domain: `app/domains/comments/` (`models.py`, `schemas.py`, `service.py`, `router.py`, `storage.py`).

### `task_comments`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `user_id` | FK → users | scoping |
| `task_id` | FK → tasks | NOT NULL — orphan/staging happens in `pending_telegram_actions`, never as a partial comment row |
| `body` | Text, nullable | image-only comments allowed |
| `source` | str | `web` \| `telegram_reply` \| `telegram_ai` |
| `source_message_id` | str, nullable | Telegram message id for dedupe |
| `ai_confidence` | float, nullable | populated only when `source=telegram_ai` |
| `created_at`, `updated_at` | datetime | |

### `comment_attachments`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `comment_id` | FK → task_comments, nullable | NULL during the sign→PUT→finalize→attach window; set when the comment is created |
| `gcs_object` | str | `users/<uid>/comments/<attachment_id>/<random_uuid>.<ext>` (uses attachment_id since comment_id may not exist yet) |
| `mime_type` | str | |
| `size_bytes` | int, nullable | filled at finalize |
| `width`, `height` | int, nullable | best-effort |
| `uploaded` | bool, default false | flipped true at finalize |
| `created_at` | datetime | |

A nightly sweep (out of v1, just a TODO) deletes `uploaded=false` rows older than 1 hour.

### `pending_telegram_actions`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `user_id` | FK | |
| `payload` | JSON | full `task_action` extracted by AI |
| `staged_attachment_ids` | JSON list | for `comment` actions where photos already in GCS |
| `telegram_message_id`, `chat_id` | str | for the inline-keyboard callback |
| `expires_at` | datetime | 1h TTL |
| `created_at` | datetime | |

Sweeper cron deletes expired rows and any orphaned GCS objects. (v1: simple "if expired, ignore on callback"; the cron is a TODO.)

## Object Storage

- New config `GCS_COMMENTS_BUCKET` in `app/config.py`.
- `app/domains/comments/storage.py` wraps the `google-cloud-storage` client. Add as a dependency.
- Bucket is **private**. All reads and writes via short-lived signed URLs (5–15 min).
- Object key scheme: `users/<user_id>/comments/<attachment_id>/<random_uuid>.<ext>`. (Keyed on attachment id since the GCS object exists before the comment row.)
- Telegram-sourced uploads stream from `getFile` URL → GCS in the bot worker; `uploaded=true` at insert.
- Web uploads use sign → PUT → finalize.

## Backend API

Mounted under the `comments` router; ownership of `task_id` and `comment_id` checked in service before any read/write (404 on cross-user, matching codebase convention).

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/tasks/{task_id}/comments` | — | list of comments (chronological, oldest→newest) with attachments hydrated |
| `POST` | `/tasks/{task_id}/comments` | `{ body?: str, attachment_ids?: [uuid] }` | created comment with attachments |
| `PATCH` | `/comments/{id}` | `{ body: str }` | updates body only |
| `DELETE` | `/comments/{id}` | — | cascades attachments; queues GCS deletes |
| `POST` | `/comments/attachments/sign-upload` | `{ filename, mime_type, size_bytes }` | `{ attachment_id, upload_url, gcs_object, expires_at }` |
| `POST` | `/comments/attachments/{id}/finalize` | — | server stat's the object, fills metadata, sets `uploaded=true` |
| `GET` | `/comments/attachments/{id}/view-url` | — | `{ url, expires_at }` short-lived signed read URL |

Tasks API (`tasks/service.py`) gains `comment_count: int` on the response (LEFT JOIN COUNT).

## Generic Telegram Task Actions

### Unified extraction type: `task_action`

Added to `app/ai/schemas.py`:

```python
class TaskAction(BaseModel):
    type: Literal["task_action"]
    action: Literal["comment", "complete", "skip", "defer", "schedule"]
    target_task_id: str | None
    target_confidence: float  # 0..1
    candidate_task_ids: list[str]  # top 2-3 if uncertain
    body: str | None = None
    attachment_telegram_file_ids: list[str] = []
    skip_reason: str | None = None
    defer_until: date | None = None
    defer_reason: str | None = None
    schedule_date: date | None = None
    schedule_time: time | None = None
```

### Action dispatcher: `app/domains/tasks/actions.py`

Single function `apply_task_action(db, user_id, action_payload) -> TaskActionResult` that routes by `action`:

```python
ACTION_HANDLERS = {
    "comment":  apply_comment_action,
    "complete": apply_complete_action,
    "skip":     apply_skip_action,
    "defer":    apply_defer_action,
    "schedule": apply_schedule_action,
}
```

Each handler calls the matching existing tasks service function and writes an `ai_audit_logs` row with `action`, `target_task_id`, `confidence`, and `auto_applied: bool`.

### Inbound pipeline (in `telegram/inbound.py`)

```
inbound message
  │
  ├─ reply_to_message_id matches a known task outbound?
  │     │
  │     ├─ yes → REPLY-TO-TASK FAST PATH
  │     │       ├─ photos present? → action="comment" (always)
  │     │       ├─ message text matches unambiguous keyword?
  │     │       │     (done|✅|complete|skip|reopen|tomorrow|next monday|...)
  │     │       │     → dispatch directly, no LLM
  │     │       ├─ otherwise → CLASSIFY-ONLY LLM call
  │     │       │     prompt: "given reply on task '<title>', classify intent
  │     │       │     into {comment, complete, skip, defer, schedule}"
  │     │       │     may return a *list* of actions (e.g. ["complete",
  │     │       │     "comment"] for "done, here's the receipt" + photo)
  │     │       └─ dispatch each via ACTION_HANDLERS
  │     │
  │     └─ no → FREE-FORM PATH
  │             ├─ run existing extraction engine with active-task context
  │             │     (id, title, status, due_date, scheduled_date, capped ~50)
  │             ├─ for each task_action item:
  │             │     ├─ confidence ≥ 0.75 and one candidate
  │             │     │     → auto-dispatch
  │             │     ├─ confidence < 0.75 or multiple candidates
  │             │     │     → insert pending_telegram_actions row,
  │             │     │       send inline keyboard with candidate titles
  │             │     └─ no candidates → fall back to journal append
  │             └─ non-task_action items → existing materializers
  │
  └─ inline-keyboard callback handler
        ├─ load pending_telegram_actions by id
        ├─ if expired → bot says "expired", delete row + GCS objects
        ├─ otherwise → dispatch with chosen task_id, delete row
```

### Confirmation messages (Telegram outbound)

- `✓ Marked done: Pick up dry cleaning`
- `📎 Added to: Pick up dry cleaning`
- `⏭ Skipped: Pick up dry cleaning (reason: too busy)`
- `→ Deferred to 2026-05-23: Pick up dry cleaning`
- `📅 Scheduled: Pick up dry cleaning at 2026-05-20 18:00`

Mirrors to the bell, same as today's outbound flow.

## Frontend

### `TaskDetailModal.tsx`

New section between fields and the existing event log:

```
Comments
  [thread, oldest → newest, scrollable]
  ┌─────────────────────────────┐
  │ 2d ago · web                │
  │ "budget is only 10k"        │
  │ [thumbnail] [thumbnail]     │
  └─────────────────────────────┘
  ...
  ┌─ composer ────────────────────┐
  │ [textarea — "add a comment"]  │
  │ [📎 attach] [paste]   [Send]  │
  └───────────────────────────────┘
```

### New components

- `CommentThread.tsx` — fetch + render list, source icon, relative time, attachment grid.
- `CommentComposer.tsx` — textarea + file input + paste + drag-drop. Manages an upload queue with per-file progress (uses `XMLHttpRequest` for progress events). `Send` enables once all uploads finalize. Failed uploads stay with a retry button without blocking others.
- `CommentBubble.tsx` — single comment row. Edit/delete on hover for `source=web`; delete only for Telegram-sourced. Shows AI confidence badge for `telegram_ai`.
- `AttachmentThumb.tsx` — fetches signed view URL, 80×80 thumbnail, click opens lightbox modal.

### Upload flow (per file)

1. `POST /comments/attachments/sign-upload` → get `attachment_id` + `upload_url`.
2. `PUT` bytes to `upload_url` (XHR with progress).
3. `POST /comments/attachments/{id}/finalize`.
4. Once all finalize, `POST /tasks/{id}/comments` with `body` + `attachment_ids`.

### `TaskCard.tsx`

Adds a small `💬 N` chip when `comment_count > 0`. Hidden otherwise.

### Empty / error states

- Empty: "No comments yet. Add notes, photos, or send a Telegram message about this task."
- Errors surface via the existing notification pattern (no new lib).

## Testing

### Backend (`pytest`)

- `tests/domains/test_comments.py` — service: create (body / image-only / both), list (scoped + chronological), patch, delete (cascades + GCS queue), finalize fills metadata, cross-user 404s, `comment_count` populates correctly.
- `tests/domains/test_comments_router.py` — endpoint shapes, GCS client mocked.
- `tests/domains/test_task_actions.py` — each handler dispatches to the right service fn, audit row written, unknown action raises.
- `tests/test_telegram_inbound.py` (extend) — reply "done", reply photo+caption, reply "done + receipt photo" → two actions, free-form high-confidence single match auto-dispatch, ambiguous → pending row + keyboard payload, callback dispatch, expired row ignored.

### Frontend (`vitest` + RTL)

- `CommentThread.test.tsx` — empty, chronological order, source/AI badge, lightbox open on thumbnail click.
- `CommentComposer.test.tsx` — typing+send, paste image runs sign→PUT→finalize, send disabled while uploads in flight, failed upload retry doesn't block others.
- `TaskCard.test.tsx` (extend) — comment-count chip visible iff `> 0`.

### GCS mocking

Fixture monkeypatches the storage client with an in-memory fake recording signed-URL calls and supporting fake PUT/GET/DELETE. No real network in tests.

### Manual verification before merge

- Post comment with text from web.
- Paste image into composer, send.
- Telegram reply "done" to bot's task message → task moves to completed.
- Free-form "budget is 10k for the redesign" → bot asks which task, or auto-attaches if confident.
- Photo + caption via reply → comment with image appears in modal.

## Migrations

One Alembic migration adding the three tables. No backfill required.

## Configuration / Deployment

- New env var: `GCS_COMMENTS_BUCKET`.
- New dep: `google-cloud-storage`.
- Service-account JSON path picked up from existing GCP credentials in the deploy environment (jarvis-assist.help VM); confirm at implementation time.

## Open / deferred

- `reopen` action (deferred).
- Lightbox carousel (deferred).
- Server-side image resizing / thumbnail variants (deferred).
- Cron sweepers for stale `uploaded=false` attachments and expired `pending_telegram_actions` (TODO; v1 logic just ignores stale rows on read).
- Comments on non-task entities (deferred — model is generic enough to extend later by adding a polymorphic `parent_type` if needed).
