# Notes domain

Owns the user's note lists: named collections of notes (each with an optional body, URL, and favourite flag, and any number of free-form tags) that can be linked to tasks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `NoteList`, `Note`, and `NoteListTask` (the list↔task link).
- `schemas.py` — request/response models and serializers (`serialize_note`, `serialize_note_list`).
- `service.py` — list/note CRUD, name resolution, tag normalization, search, and task linking; emits the `notes` Effect.
- `router.py` — HTTP surface mounted at `/api/notes`.

## Model and invariants

- `NoteList` name is unique per user **case-insensitively**, enforced in the service (no DB constraint); empty names are rejected.
- `Note` belongs to a list; `title` is required and trimmed, `body` defaults to `""`, `url` is optional, `is_favourite` defaults false.
- `Note.tags` is a JSON list (`[]` by default) of free-form labels. It is the only state mechanism: there are no typed `status`/`rating` columns and no reserved tag namespaces.
- `NoteListTask` is unique on `(list_id, task_id)`; linking is idempotent, and a linked task must be owned by the user.
- Every read/write is scoped by `user_id`; deleting a list cascade-deletes its notes and task links in the service.

## Tags

`_normalize_tags` is the single normalization seam — the API and the Assistant both go through it on every write:

- Each tag is trimmed; blanks are dropped.
- Duplicates are removed case-insensitively (casefold), **preserving the first-seen casing**.
- Limits: a tag may be at most **50** characters, and a note may carry at most **20** tags. A violation raises `ValueError`, which the router maps to a 400.
- On update, an explicit empty list clears the Tags; an omitted `tags` leaves them untouched (`model_dump(exclude_unset=True)` distinguishes the two).
- `list_tags` is the vocabulary read: each distinct Tag with the number of Notes carrying it. Because normalization is per-Note, `Tried` and `tried` may coexist; they count together (casefold), and the **most frequent spelling** is shown as the display Tag (ties break lexicographically ascending). Ordered by count descending, then display Tag ascending.

## Endpoints (`/api/notes`)

- `GET/POST /lists`, `PATCH/DELETE /lists/{list_id}` — list CRUD.
- `POST /lists/{list_id}/tasks`, `DELETE /lists/{list_id}/tasks/{task_id}` — link/unlink a task.
- `GET /tags` — the Tag vocabulary as `[{tag, count}]` (see Tags above).
- `GET ""` — list notes, filterable by `list_id`, `favourites_only`, free-text `q`, and a repeated `tag` query parameter (e.g. `?tag=tried&tag=good`).
- `POST ""`, `PATCH/DELETE /{note_id}` — note CRUD; `PATCH` can move a note to another list.

## Capture policy

- A Note is reference material (an article, recipe, link, or a note the user asked to save). Plans, idea lists and anything the user wants to track or act on are captured as tasks — one task per item — never as one plan Note; the Assistant's prompt and `notes.add` description say so (ADR-0052).

## Behavior and gotchas

- Every write emits the `notes` Effect.
- The `tag` filter is exact and case-insensitive; multiple tags **AND** together, so every requested tag must be present on the note.
- Search (`q`) matches case-insensitively over list name, title, body, **and tag values**: the whole query first, then any single token.
- `resolve_note_list` / `get_or_create_note_list` resolve a list by id or case-insensitive name — used by the Assistant's `notes.*` Capabilities.
- Cross-domain: reads `tasks.models.Task` to link; no writes to other domains.

## Frontend

- `frontend/src/pages/Notes.tsx`, `api/notes.ts`, `hooks/useNotes.ts`, `types/notes.ts`; View Component `notes.list` (`viewComponents/NoteListView.tsx`).

## Tests

- `backend/tests/domains/test_notes_router.py`, `backend/tests/domains/test_notes_service.py`, `backend/tests/test_capabilities_notes.py`.
