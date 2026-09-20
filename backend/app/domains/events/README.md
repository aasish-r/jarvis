# Events domain

Owns generic, user-recorded events — a lightweight dated `GenericEvent` with a free-form JSON payload — used for milestones, reflections, and other one-off records. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `GenericEvent`.
- `schemas.py` — create/update/response models.
- `service.py` — owns the `events` `OwnerScopedResource` (which declares the `events` Effect) and the `create_event` wrapper used by the suggestions materializer.
- `router.py` — HTTP surface built by `app.core.resource_router.owned_resource_router`, mounted at `/api/events`.

## Model and invariants

- Fields: `user_id`, `source_id` (nullable FK to `input_sources`), `date`, `event_type`, `category`, `title`, `data` (JSON), `status`.
- `status` defaults to `pending_review`; downstream readers expect confirmed rows (fitness milestones filter `status == "confirmed"`).
- `event_type` and `category` are conventions, not a DB enum — there is no uniqueness constraint.
- Every read/write is scoped to the owning `user_id`.

## Endpoints (`/api/events`)

- `GET ""`, `GET /{event_id}` — list/read.
- `POST ""`, `PATCH /{event_id}`, `DELETE /{event_id}` — create/update/delete.

## Behavior and gotchas

- No route calls `db.commit()` explicitly; the domain relies on `get_db()` committing at request end (services only `flush`).
- The `events` resource uses the shared `OwnerScopedResource` (the same shape as sleep/mental/fitness/nutrition) and declares the `events` Effect on every write; reads declare none.
- Cross-domain: `fitness.milestones` reads confirmed `fitness_milestone` events; `journal` links events by `source_id`; the suggestions domain materializes `event` and `fitness_milestone` extractions into here.
- Distinct from `tasks/events_models.py` (`TaskEvent`), which is a task status-transition log.

## Tests

- Backend: `backend/tests/domains/test_events.py`.
