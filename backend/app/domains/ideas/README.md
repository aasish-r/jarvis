# Ideas domain

Owns the user's idea lists: named collections of ideas (each with an optional note, URL, and favourite flag) that can be linked to tasks. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `IdeaList`, `Idea`, and `IdeaListTask` (the list↔task link).
- `schemas.py` — request/response models and serializers (`serialize_idea`, `serialize_idea_list`).
- `service.py` — list/idea CRUD, name resolution, search, and task linking; emits the `ideas` Effect.
- `router.py` — HTTP surface mounted at `/api/ideas`.

## Model and invariants

- `IdeaList` name is unique per user **case-insensitively**, enforced in the service (no DB constraint); empty names are rejected.
- `Idea` belongs to a list; `title` is required and trimmed, `note` defaults to `""`, `url` is optional, `is_favourite` defaults false.
- `IdeaListTask` is unique on `(list_id, task_id)`; linking is idempotent, and a linked task must be owned by the user.
- Every read/write is scoped by `user_id`; deleting a list cascade-deletes its ideas and task links in the service.

## Endpoints (`/api/ideas`)

- `GET/POST /lists`, `PATCH/DELETE /lists/{list_id}` — list CRUD.
- `POST /lists/{list_id}/tasks`, `DELETE /lists/{list_id}/tasks/{task_id}` — link/unlink a task.
- `GET ""` — list ideas, filterable by `list_id`, `favourites_only`, and free-text `q`.
- `POST ""`, `PATCH/DELETE /{idea_id}` — idea CRUD; `PATCH` can move an idea to another list.

## Behavior and gotchas

- Every write emits the `ideas` Effect.
- Search (`q`) matches case-insensitively over list name, title, and note: the whole query first, then any single token.
- `resolve_idea_list` / `get_or_create_idea_list` resolve a list by id or case-insensitive name — used by the Assistant's `ideas.*` Capabilities.
- Cross-domain: reads `tasks.models.Task` to link; no writes to other domains.

## Frontend

- `frontend/src/pages/Ideas.tsx`, `api/ideas.ts`, `hooks/useIdeas.ts`, `types/ideas.ts`; View Component `ideas.list` (`viewComponents/IdeaListView.tsx`).

## Tests

- `backend/tests/domains/test_ideas_router.py`, `backend/tests/domains/test_ideas_service.py`, `backend/tests/test_capabilities_ideas.py`.
