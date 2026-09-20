# Sleep domain

Owns sleep logs (`SleepLog`): bed/wake times, quality score, naps, and notes. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `SleepLog`.
- `schemas.py` — create/update/response models.
- `service.py` — owns the `sleep_logs` `OwnerScopedResource` (which declares the `sleep` Effect) and the capability-facing get/create/delete plus `list_recent_sleep_logs` wrappers.
- `router.py` — HTTP surface built by `app.core.resource_router.owned_resource_router`, mounted at `/api/sleep`.

## Model and invariants

- `SleepLog.status` defaults to `pending_review`.
- Fields: required `date`; optional `bed_time`, `wake_time`, `quality_score`, `nap_minutes`, `notes`, `source_id`.
- All reads/writes are user-scoped through `OwnerScopedResource`.
- **Legacy/thin domain**: no range validation on `quality_score` and no per-day uniqueness constraint. Writes declare the `sleep` Effect.

## Endpoints (`/api/sleep`)

- `GET /logs`, `POST /logs` — list, create.
- `GET /logs/{id}`, `PATCH /logs/{id}`, `DELETE /logs/{id}` — fetch, update, delete.

## Behavior and gotchas

- Routes do not call `db.commit()` explicitly; persistence relies on `get_db()` committing at request end.
- Every create/update/delete declares the `sleep` Effect: the `sleep_logs` resource emits it, so the router factory and the capability wrappers share one declaration.
- `list_recent_sleep_logs` is not exposed by the router; it is consumed by the AI capability layer (`app/ai/capabilities/sleep.py`). Its window is anchored on the user-local date (`app.core.time.today`). Other domains read `SleepLog` directly (planner `compute_day`, journal, suggestions).

## Frontend

- `frontend/src/api/sleep.ts` (`getSleepLogs`). There is no dedicated sleep page or component.

## Tests

- `backend/tests/domains/test_sleep.py`.
