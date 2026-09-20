# Health Connect domain

Ingestion boundary for Android Health Connect: a paired device pushes batches of periods, workouts, and daily activity into the owning user's records. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `HealthConnectSync` (per-user connection/cursor state) and `HealthConnectDailyActivity` (per-day steps and active calories).
- `schemas.py` — `HealthConnectSyncRequest` plus the `PeriodImport` / `WorkoutImport` / `DailyActivityImport` row models and their ordering/dedup validators.
- `service.py` — `sync_health_connect` (the ownership-validation and upsert routine), `disconnect_health_connect`, `get_sync_status`, and the `period_rail` read.
- `router.py` — HTTP surface mounted at `/api/health-connect`; all ORM access lives in `service.py`.

## Model and invariants

- `HealthConnectSync.user_id` is the primary key — one sync row per user — holding `connected_at`, `disconnected_at`, `last_synced_at`, `cursor`.
- `HealthConnectDailyActivity` is unique per `(user_id, date)` (`uq_health_connect_activity_user_date`).
- Periods upsert into `health.MenstrualCycle` (`source_kind='health_connect'`, unique `source_record_id`); workouts into `fitness.PhysicalFitnessLog` (`source_kind='health_connect'`); daily activity stays local.
- Every incoming `source_id` is checked first: a record already owned by another user is rejected. A sync while `disconnected_at` is set is rejected.
- `POST /sync` is device-authenticated (wellbeing device token), so `device.user_id` is the owner; the other routes use the session user.

## Endpoints (`/api/health-connect`)

- `POST /sync` — upsert a full device batch; `409` if disconnected, `422` on a cross-user `source_id`, returns `{ok, cursor}`.
- `GET /status` — connection state and last sync; reports categories `["periods", "steps", "workouts"]`.
- `POST /disconnect` — stamps `disconnected_at`; later syncs are refused.
- `GET /rail` — cycle timeline data (`recorded`, `estimate`) for the cycle rail, scoped through `health.access.resolve_period_profile`; `404` when the profile is not visible.

## Behavior and gotchas

- Emits Effect `health` on every sync and on `disconnect` via `write_effect(EffectResource.health)`; emits `fitness` too when the batch contains workouts.
- Workout `started_at` is normalized to UTC and stored naive; `duration_minutes` is computed from `end_time - start_time`.
- Daily activity always updates `steps` / `source_label`, but only overwrites `active_calories_burned` when the incoming value is non-null.
- Each sync upserts `cursor` and `last_synced_at`; `connected_at` is only set the first time.
- The rail estimates the next cycle start from the median interval of the last 7 starts, with `late_days` measured against the owner's local day via `app.core.time.today`.

## Frontend

- `frontend/src/hooks/useHealthCycleRail.ts`, `frontend/src/components/HealthCycleRail.tsx`.
- `frontend/src/api/health.ts`, `frontend/src/types/health.ts`.

## Tests

- `backend/tests/domains/test_health_connect.py`
