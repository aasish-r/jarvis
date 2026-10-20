# Sleep domain

Owns sleep: the user's manual/declared sleep logs (`SleepLog`), the device sleep evidence uploaded by the Android app (Health Connect session summaries, merged activity spans, device-derived windows), and the server-side sleep/wake inference the coach reads (#194). This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `SleepLog` plus three device-evidence tables: `SleepEvidenceSession`, `SleepActivityWindow`, `SleepDeviceWindow`.
- `inference.py` — pure sleep/wake inference (night buckets, Health Connect/phone-activity derivation, source priority, confidence, signal gating, manual override, usual sleep window). No DB, no clock beyond the passed `now`.
- `schemas.py` — create/update/response models for sleep logs.
- `service.py` — owns the `sleep_logs` `OwnerScopedResource` (which declares the `sleep` Effect), the capability-facing get/create/delete plus `list_recent_sleep_logs` wrappers, the evidence receiver (`record_sleep_evidence`), and the coach read seam (`read_sleep_inference`).
- `router.py` — HTTP surface for sleep logs built by `app.core.resource_router.owned_resource_router`, mounted at `/api/sleep`.

## Model and invariants

- `SleepLog.status` defaults to `pending_review`.
- Fields: required `date`; optional `bed_time`, `wake_time`, `quality_score`, `nap_minutes`, `notes`, `source_id`.
- All reads/writes are user-scoped through `OwnerScopedResource`.
- **Legacy/thin domain**: no range validation on `quality_score` and no per-day uniqueness constraint. Writes declare the `sleep` Effect.
- Evidence instants are stored naive UTC (like every imported Health Connect record); reads convert to the user's profile timezone (`app.core.time.user_tz`).
- `SleepEvidenceSession` is unique per `(user_id, source_id)`; `SleepActivityWindow` per `(user_id, started_at, ended_at, kind)`; `SleepDeviceWindow` per `(user_id, started_at, ended_at, source)`. These unique keys are why the receiver replaces a category atomically instead of upserting row by row.

## Endpoints (`/api/sleep`)

- `GET /logs`, `POST /logs` — list, create.
- `GET /logs/{id}`, `PATCH /logs/{id}`, `DELETE /logs/{id}` — fetch, update, delete.

The inference read seam has **no HTTP route** in wave 1: the coach (#198) and the timetable seed (#195) consume `read_sleep_inference` directly.

## Behavior and gotchas

- Routes do not call `db.commit()` explicitly; persistence relies on `get_db()` committing at request end.
- Every create/update/delete declares the `sleep` Effect: the `sleep_logs` resource emits it, so the router factory and the capability wrappers share one declaration.
- `list_recent_sleep_logs` is not exposed by the router; it is consumed by the AI capability layer (`app/ai/capabilities/sleep.py`). Its window is anchored on the user-local date (`app.core.time.today`). Other domains read `SleepLog` directly (planner `compute_day`, journal, suggestions).

## Device sleep evidence + inference (#194)

- The Android app (#175) uploads a retained snapshot of *derived* evidence as additive fields on `POST /api/health-connect/sync`: `sleep_sessions` (Health Connect session summaries), `activity_windows` (merged activity/inactivity spans), `sleep_windows` (device-derived nightly windows). The health_connect receiver validates the payload and calls `record_sleep_evidence`; the sleep domain owns the rows.
- An absent field means "this client sent no evidence for that category" and leaves stored rows untouched; a present list (even `[]`) replaces that category, because the device uploads its full retained snapshot each sync. Retention is **14 days**, pruned on every sync that carries evidence.
- No raw stage-level records or per-event transition streams are stored — only summaries and merged windows.
- `read_sleep_inference(db, user_id)` returns the last 14 completed local nights (night `D` = `D-1 20:00 → D 12:00` local) with, per night: the evidence-inferred window, the manual override, the resolved window, `is_manual_override`, `is_signal_eligible` and a `suppression_reason`; plus a `usual_sleep_window` aggregate. It is deterministic, read-only, and never calls the device or Google.
- **Source priority:** Health Connect > watch > phone activity. Health Connect windows come from session clusters (merged on a < 60 min gap); the phone fallback is the longest inactive span clipped to the night (≥ 4 h). Device-derived windows fill in only when the summaries they came from are absent. `watch` is a reserved tier: watch sleep data arrives through Health Connect today.
- **Confidence is always stated:** Health Connect `high`/`medium`/`low` by duration+stages; phone activity `medium` at ≥ 6 h uninterrupted, else `low`. A night with no evidence has no window — never "slept zero".
- **Signal gating:** only Health Connect/watch windows at medium-or-better confidence, and manual corrections, are `signal_eligible`; phone-activity-only inference is never signal-eligible (no watch/no Health Connect ⇒ no sleep signal). #198 owns the pattern/first-week thresholds.
- **Manual fallback:** a `SleepLog(date=D)` carrying both `bed_time` and `wake_time` is the night ending on D and overrides inference for that night (source `manual`, confidence `high`); the inferred window is retained alongside it. Partial logs do not override. The usual sleep window is the circular median bed/wake over signal-eligible nights and is what #195 seeds the declared timetable from.

## Frontend

- `frontend/src/api/sleep.ts` (`getSleepLogs`). There is no dedicated sleep page or component.

## Tests

- `backend/tests/domains/test_sleep.py`
- `backend/tests/domains/test_sleep_inference.py` — pure night bucketing, HC/phone derivation, priority, confidence, gating, manual override, usual window.
- `backend/tests/domains/test_sleep_evidence.py` — receiver persistence/backward compatibility/validation/retention and the read seam.
- Migration M4 `2026_10_20_sleep_evidence` (chained on `2026_10_20_coaching_signal_state`) creates the three evidence tables; verified up/down on a scratch DB.
