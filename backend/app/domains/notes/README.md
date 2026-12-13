# Notes domain

Owns the user's note lists: named collections of notes (each with an optional body, URL, and favourite flag, and any number of free-form tags) that can be linked to tasks. A note is also a comment parent (see the comments domain): note responses carry `comment_count`. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `NoteList`, `Note`, and `NoteListTask` (the list↔task link).
- `schemas.py` — request/response models and serializers (`serialize_note`, `serialize_note_list`).
- `service.py` — list/note CRUD, name resolution, tag normalization, search, and task linking; emits the `notes` Effect.
- `router.py` — HTTP surface mounted at `/api/notes`.

## Model and invariants

- `NoteList` name is unique per user **case-insensitively**, enforced in the service (no DB constraint); empty names are rejected.
- `Note` belongs to a list; `title` is required and trimmed, `body` defaults to `""`, `url` is optional, `is_favourite` defaults false.
- `Note.tags` is a JSON list (`[]` by default) of free-form labels. It is the only state mechanism: there are no typed `status`/`rating` columns and no reserved tag namespaces.
- `Note.comment_count` is **computed, not stored**: `service.py` attaches it to the row for response serialization (one grouped query per note list, one query per single-note read). It counts comments whose `note_id` is the note; see the comments domain for the parent seam.
- `NoteListTask` is unique on `(list_id, task_id)`; linking is idempotent, and a linked task must be owned by the user.
- Every read/write is scoped by `user_id`; deleting a list cascade-deletes its notes and task links in the service. Deleting a note or a list also deletes the notes' comments and attachments (`comments.service.delete_comments_for_notes`), because SQLite does not enforce the FK cascade.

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
- `GET ""` — list notes, filterable by `list_id`, `favourites_only`, free-text `q`, and a repeated `tag` query parameter (e.g. `?tag=tried&tag=good`). Every note response (list, create, patch) carries `comment_count`.
- `POST ""`, `PATCH/DELETE /{note_id}` — note CRUD (`DELETE` is a soft delete: `Note.deleted_at`, #576); `POST /{note_id}/restore` undoes it, with its comments and attachments; `PATCH` can move a note to another list. Note comments are served by the comments domain at `GET/POST /api/comments/notes/{note_id}/comments`.

## Capture policy

- A Note is one item: a candidate the user is considering ("maybe grow medicinal plants"), reference material (an article, recipe, link), or a note the user asked to save. A multi-item plan or idea list is captured as **one Note per item**, never one prose Note that lists them; the Assistant files candidates unprompted, searching and reusing the existing list/notes first (ADR-0053; ADR-0052 is superseded for capture semantics).
- Only a commitment the user has decided to do is a Task. A discussion that weighs several candidates produces one *decision* task, never one task per candidate. A note's state ("explored", "dropped", "considering") is a Tag in the user's own wording — never a typed field, and never a deletion.
- A Note is an annotation parent: thoughts, things to try and photos about it live in its **comments** (comments domain), read/written by the Assistant through `notes.comments` / `notes.comment`.

## Behavior and gotchas

- Every write emits the `notes` Effect.
- A deleted note is only hidden (`deleted_at`): lists, tags, search and comment writes skip it, its comments stay attached, and Undo restores it. Deleting a whole list is still a hard delete. There is no purge job.
- The `tag` filter is exact and case-insensitive; multiple tags **AND** together, so every requested tag must be present on the note.
- Search (`q`) matches case-insensitively over list name, title, body, **and tag values**: the whole query first, then any single token.
- `resolve_note_list` / `get_or_create_note_list` resolve a list by id or case-insensitive name — used by the Assistant's `notes.*` Capabilities.
- Cross-domain: reads `tasks.models.Task` to link and `comments.models.TaskComment` to count comments; no writes to other domains.

## Frontend

- `frontend/src/pages/Notes.tsx` (no list column: the page heading is the list switcher, `components/NotesListSwitcher.tsx` — a popover of lists with note counts and linked-task chips plus "+ New list"; the selected list's linked task also shows beside the subtitle), `api/notes.ts`, `hooks/useNotes.ts`, `types/notes.ts`; View Component `notes.list` (`viewComponents/NoteListView.tsx`). The editor fills its host and, in the detail modal, shares the modal's one footer (Cancel, Save); Escape or a click outside with unsaved edits keeps the draft and says so; a tag over 50 characters is stopped with a message that states the limit; card previews clamp to 3 lines; the whole card takes the focus ring (`ui/RowButton.tsx`); Delete a note shows an Undo toast.

## Tests

- `backend/tests/domains/test_notes_router.py`, `backend/tests/domains/test_notes_service.py`, `backend/tests/domains/test_notes_comment_count.py`, `backend/tests/test_capabilities_notes.py`.
