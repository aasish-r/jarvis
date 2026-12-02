# Health Connect domain

Ingestion boundary for Android Health Connect: a paired device pushes batches of periods, workouts, daily activity, and (additively) sleep evidence into the owning user's records. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `HealthConnectSync` (per-user connection/cursor state) and `HealthConnectDailyActivity` (per-day steps and active calories).
- `schemas.py` — `HealthConnectSyncRequest` plus the `PeriodImport` / `WorkoutImport` / `DailyActivityImport` row models and their ordering/dedup validators, plus the additive `SleepSessionImport` / `ActivityWindowImport` / `SleepWindowImport` sleep-evidence models (#194).
- `service.py` — `sync_health_connect` (the ownership-validation and upsert routine), `disconnect_health_connect`, `get_sync_status`, and the `period_rail` read. Sleep evidence is validated here and persisted by the sleep domain (`sleep.service.record_sleep_evidence`).
- `router.py` — HTTP surface mounted at `/api/health-connect`; all ORM access lives in `service.py`.

## Model and invariants

- `HealthConnectSync.user_id` is the primary key — one sync row per user — holding `connected_at`, `disconnected_at`, `last_synced_at`, `cursor`.
- `HealthConnectDailyActivity` is unique per `(user_id, date)` (`uq_health_connect_activity_user_date`).
- Periods upsert into `health.MenstrualCycle` (`source_kind='health_connect'`, unique `source_record_id`); workouts into `fitness.PhysicalFitnessLog` (`source_kind='health_connect'`); daily activity stays local.
- Every incoming `source_id` is checked first: a record already owned by another user is rejected. A sync while `disconnected_at` is set is rejected.
- `POST /sync` is device-authenticated (wellbeing device token), so `device.user_id` is the owner; the other routes use the session user.

## Endpoints (`/api/health-connect`)

- `POST /sync` — upsert a full device batch; `409` if disconnected, `422` on a cross-user `source_id` or an invalid sleep-evidence payload, returns `{ok, cursor}`.
- `GET /status` — connection state and last sync; reports categories `["periods", "steps", "workouts"]`.
- `POST /disconnect` — stamps `disconnected_at`; later syncs are refused.
- `GET /rail` — cycle timeline data (`recorded`, `estimate`) for the cycle rail, scoped through `health.access.resolve_period_profile`; `404` when the profile is not visible.

## Behavior and gotchas

- Emits Effect `health` on every sync and on `disconnect` via `write_effect(EffectResource.health)`; emits `fitness` too when the batch contains workouts.
- Workout `started_at` is normalized to UTC and stored naive; `duration_minutes` is computed from `end_time - start_time`.
- Daily activity always updates `steps` / `source_label`, but only overwrites `active_calories_burned` when the incoming value is non-null.
- Each sync upserts `cursor` and `last_synced_at`; `connected_at` is only set the first time.
- The rail estimates the next cycle start from the median interval of the last 7 starts, with `late_days` measured against the owner's local day via `app.core.time.today`.

## Sleep evidence (additive, #194)

- #175 uploads three additive fields on `POST /sync`: `sleep_sessions` (Health Connect session summaries), `activity_windows` (merged device activity spans), `sleep_windows` (device-derived nightly windows with mandatory source + confidence). The route validates shape, timezone-awareness, ordering, duration bounds, canonical stage keys and the device's hard caps (48 sessions / 96 activity windows / 28 sleep windows) — a bad batch is rejected whole with `422`, no partial writes.
- **Absent vs empty:** an absent field means this client sent no evidence for that category and leaves stored rows untouched (older apps keep working); a present list (including `[]`) replaces that category, because the device uploads its full retained snapshot each sync.
- Persistence, 14-day retention and inference belong to the sleep domain; this transport domain owns nothing but the validation and the call. Instants are normalized to naive UTC like every other imported Health Connect record.
- The sync declares `health` as before, and additionally the `sleep` effect when any sleep field is present. `GET /status` categories are intentionally unchanged (`periods, steps, workouts`): the fields are additive and the client contract does not move.

## Frontend

- The Health page's Cycle card (#555) shows imported periods: built server-side in `backend/app/health_page/conditions.py` and drawn by `frontend/src/components/health/HealthCard.tsx`. Shown to a shared viewer only with period access.
- `frontend/src/api/health.ts`, `frontend/src/types/health.ts`.

## Tests

- `backend/tests/domains/test_health_connect.py`
- Sleep evidence receiver: covered in `backend/tests/domains/test_sleep_evidence.py` (the sleep domain owns the rows; this route is the ingestion path).
