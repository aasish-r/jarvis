# Comments domain

Owns comments on a task **or** a note and their image attachments, including the direct-to-GCS signed-URL upload flow. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `TaskComment` (kept name; one comments table for both parents), `CommentAttachment` (cascade-deleted with its comment).
- `schemas.py` — comment and attachment request/response models.
- `service.py` — comment CRUD and the staged attachment lifecycle.
- `storage.py` — GCS wrapper: signed upload/view URLs, stat, delete.
- `router.py` — HTTP surface mounted at `/api`.

Comment writes declare the `comments` Effect through the typed seam
(`write_effect(EffectResource.comments)`); the resource was added by the Phase 1
sweep (ADR-0007 amendment) so these writes are no longer invisible to the
client cache.

## Model and invariants

- A comment has **exactly one parent**: a task (`task_id`) or a note (`note_id`). `task_id` is nullable, `note_id` is a nullable FK to `notes.id` (`ON DELETE CASCADE`, indexed), and `ck_task_comments_exactly_one_parent` enforces the XOR. All pre-note rows are ordinary task comments and are unchanged.
- `TaskComment` also stores `user_id`, nullable `body`, `source` (`web | ai`, plus legacy `telegram_reply | telegram_ai` rows), optional `source_message_id`, and `ai_confidence`.
- A comment must have a body **or** at least one attachment (`ValueError` otherwise).
- `CommentAttachment.comment_id` is nullable: rows are created detached, then claimed by a comment. `uploaded` marks bytes present in GCS.
- Attaching requires the attachment to belong to the same user, have `comment_id IS NULL`, and not be claimed by a health occurrence (`HealthOccurrenceAttachment`). The same claiming rules apply to task and note comments.
- Upload size cap is 25 MB; the object key is `users/{user_id}/comments/{attachment_id}/{uuid}.{ext}`.
- Deleting a comment deletes its attachment rows and their GCS objects (best-effort; GCS failures are logged, not raised).
- `delete_comments_for_notes(db, user_id, note_ids)` removes every comment and attachment on those notes (GCS best-effort). Note and note-list deletes call it, because SQLite does not enforce `ON DELETE CASCADE`. Migration `2026_12_13_orphan_note_comments` cleaned up rows orphaned before this.

## Service seam

The Assistant and the routers both use these two functions; keep the names and keyword shapes stable:

- `list_comments(db, user_id, *, task_id=None, note_id=None)` — exactly one parent, ownership-checked (`LookupError` when the parent is missing or another user's), oldest-first.
- `create_comment(db, user_id, *, body, attachment_ids, source="web", task_id=None, note_id=None)` — exactly one parent (`ValueError` otherwise), same attachment claiming as before. `source_message_id`/`ai_confidence` are optional keyword extensions used by the task action materializer.
- `list_comments_for_task(db, user_id, task_id)` remains as a thin task-only wrapper, and `create_comment` still accepts the materializer's legacy positional task id (`create_comment(db, user_id, task_id, ...)`); new callers use keyword parents.

## Endpoints (`/api`)

- `GET/POST /tasks/{task_id}/comments` — list (task must be owned) or create (`source` is forced to `web`).
- `GET/POST /comments/notes/{note_id}/comments` — the same for a note (`404` when the note is missing or another user's; `source` forced to `web`).
- `PATCH/DELETE /comments/{comment_id}` — edit body or delete, whichever parent the comment has.
- `POST /comments/attachments/sign-upload` — reserve a row and return a signed PUT URL (600s).
- `POST /comments/attachments/{attachment_id}/finalize` — stat GCS, persist size/mime, mark uploaded (`404` if the object is missing).
- `GET /comments/attachments/{attachment_id}/view-url` — signed GET URL (600s).

## Behavior and gotchas

- All bytes flow browser/caller ↔ GCS via short-lived signed URLs; the FastAPI process never holds image data.
- `storage.py` signs locally with key-file credentials, but on GCE metadata credentials routes signing through the IAM `signBlob` API (`service_account_email` + `access_token`).
- `create_comment` is also called by the task action materializer (default source `ai`); `create_detached_attachment` creates already-uploaded detached rows for callers that have the bytes in GCS.
- Every persisted comment/attachment write (comment create/update/delete, attachment register/finalize, detached attachment create) declares `EffectResource.comments`.
- SQLite does not enforce `ON DELETE CASCADE` (`PRAGMA foreign_keys` is off), so deleting a note does not currently clean up its comment rows at the DB level; the rows are unreachable because every read re-checks note ownership.

## Frontend

- `frontend/src/components/CommentThread.tsx`, `CommentComposer.tsx`, `CommentBubble.tsx` (rendered by `TaskDetailModal.tsx` and the note detail surface).
- `frontend/src/api/comments.ts`, `frontend/src/types/comments.ts`.

## Tests

- Backend: `backend/tests/domains/test_comments_models.py`, `test_comments_service.py`, `test_comments_router.py`, `test_comments_storage.py`, `test_task_comment_count.py`. Note comment reads/counts are covered in `test_notes_comment_count.py`.
