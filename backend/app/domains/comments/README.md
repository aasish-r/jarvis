# Comments domain

Owns per-task comments and their image attachments, including the direct-to-GCS signed-URL upload flow. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `TaskComment`, `CommentAttachment` (cascade-deleted with its comment).
- `schemas.py` — comment and attachment request/response models.
- `service.py` — comment CRUD and the staged attachment lifecycle.
- `storage.py` — GCS wrapper: signed upload/view URLs, stat, delete.
- `router.py` — HTTP surface mounted at `/api`.

Comment writes declare the `comments` Effect through the typed seam
(`write_effect(EffectResource.comments)`); the resource was added by the Phase 1
sweep (ADR-0007 amendment) so these writes are no longer invisible to the
client cache.

## Model and invariants

- `TaskComment` stores `task_id`, `user_id`, nullable `body`, `source` (`web | ai`, plus legacy `telegram_reply | telegram_ai` rows), optional `source_message_id`, and `ai_confidence`.
- A comment must have a body **or** at least one attachment (`ValueError` otherwise).
- `CommentAttachment.comment_id` is nullable: rows are created detached, then claimed by a comment. `uploaded` marks bytes present in GCS.
- Attaching requires the attachment to belong to the same user, have `comment_id IS NULL`, and not be claimed by a health occurrence (`HealthOccurrenceAttachment`).
- Upload size cap is 25 MB; the object key is `users/{user_id}/comments/{attachment_id}/{uuid}.{ext}`.
- Deleting a comment deletes its attachment rows and their GCS objects (best-effort; GCS failures are logged, not raised).

## Endpoints (`/api`)

- `GET/POST /tasks/{task_id}/comments` — list (task must be owned) or create (`source` is forced to `web`).
- `PATCH/DELETE /comments/{comment_id}` — edit body or delete.
- `POST /comments/attachments/sign-upload` — reserve a row and return a signed PUT URL (600s).
- `POST /comments/attachments/{attachment_id}/finalize` — stat GCS, persist size/mime, mark uploaded (`404` if the object is missing).
- `GET /comments/attachments/{attachment_id}/view-url` — signed GET URL (600s).

## Behavior and gotchas

- All bytes flow browser/caller ↔ GCS via short-lived signed URLs; the FastAPI process never holds image data.
- `storage.py` signs locally with key-file credentials, but on GCE metadata credentials routes signing through the IAM `signBlob` API (`service_account_email` + `access_token`).
- `create_comment` is also called by the task action materializer (default source `ai`); `create_detached_attachment` creates already-uploaded detached rows for callers that have the bytes in GCS.
- Every persisted comment/attachment write (comment create/update/delete, attachment register/finalize, detached attachment create) declares `EffectResource.comments`.

## Frontend

- `frontend/src/components/CommentThread.tsx`, `CommentComposer.tsx`, `CommentBubble.tsx` (rendered by `TaskDetailModal.tsx`).
- `frontend/src/api/comments.ts`, `frontend/src/types/comments.ts`.

## Tests

- Backend: `backend/tests/domains/test_comments_models.py`, `test_comments_service.py`, `test_comments_router.py`, `test_comments_storage.py`, `test_task_comment_count.py`.
