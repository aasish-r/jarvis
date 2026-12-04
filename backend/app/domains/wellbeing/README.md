# Wellbeing domain

Owns digital-attention telemetry from the Chrome extension and Android app: device pairing, allowlisted event ingest, per-day rollups, and the read-side summary consumed by Planner. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `WellbeingDevice`, `WellbeingLinkToken`, `WellbeingEvent`, `WellbeingDailyRollup`, `WellbeingTrackedDomain`.
- `schemas.py` — ingest/event validation, tracked-domain upsert, summary response models.
- `auth.py` — device-token auth (`device_id.secret`, bcrypt against `token_hash`; revoked devices fail). `authenticate_device` is the single non-raising verifier; `get_device_from_token` maps its `DeviceAuthError` to the wellbeing 401s and Conversation's `get_conversation_user` reuses it (ADR-0029).
- `linking.py` — pairing-code lifecycle; seeds the default web and Android allowlists on first exchange.
- `ingest.py` — validates against the user's allowlist, drops titles when `capture_titles=False`, persists events.
- `rollups.py` — idempotent per-`(user, date)` recompute; `iter_paired_sessions` is the single home of web and Android active-seconds window arithmetic (grace, terminator set, 1800s clamp). Its private arithmetic wrappers stay internal to the domain.
- `sessions.py` — the public session-pairing seam other domains import: `group_sessions` (the one open/close state machine), `session_seconds` (one grouped session's active seconds, bounded by the caller's end), and `source_label` (the raw lower-cased domain/package vocabulary). Re-exports `ensure_utc`.
- `classifier.py` — domain/package → category default maps (`social`, `entertainment`, `news`, `professional`, `other`) plus seed lists.
- `service.py` — read-side `summary()`, `planner_day_wellbeing()` (whose segments project the same paired windows through `sessions`), `wipe_user_data()`, plus the device and tracked-domain CRUD helpers the router calls.
- `router.py` — HTTP surface, mounted at `/api/wellbeing`; all ORM access lives in `service.py`.

## Model and invariants

- Valid `event_type`s: `tab_opened`, `tab_focused`, `tab_blurred`, `tab_closed`, `scroll_burst`, `idle_30s`, `app_focused`, `app_blurred`; anything else is skipped.
- Web events key by `domain`; Android events key by `app_package`. `platform` is `web` or `android`.
- `WellbeingDailyRollup` unique on `(user_id, date, platform, domain, app_package)`.
- `WellbeingTrackedDomain` unique on `(user_id, kind, domain, app_package)`; `kind ∈ web | android`.
- Pairing codes are 6 chars, 10-minute TTL, one-time (`consumed_at`). The raw token (`device_id.secret`) is returned once; only the bcrypt hash is stored.
- Rollups and the summary window bucket by the user's local day via `app.core.time.day_bounds`, not UTC.

## Endpoints (`/api/wellbeing`)

- JWT: `POST /link`, `GET /devices`, `DELETE /devices/{device_id}` (revoke), `GET/POST /domains`, `DELETE /domains/{identifier}`, `GET /summary` (rejects ranges over 366 days), `POST /wipe`.
- No-auth (the code authorizes): `POST /exchange` — 410 when expired or already consumed.
- Device-token: `POST /events` (202; triggers rollup recompute for touched dates), `GET /config` (enabled web allowlist, `flush_interval_seconds=900`).

## Behavior and gotchas

- Ingest skips events whose domain/app_package has no enabled tracked entry; when the entry has `capture_titles=False` the stored `title` is `None`.
- Android ingest additionally dedups on `(event_type, app_package, occurred_at)` per device, within the batch and against existing rows.
- `summary()` reads `wellbeing_daily_rollups`; `by_hour` is recomputed from raw events because rollups carry no hour granularity; `group_by` is accepted but output always includes every grouping. Its UTC instant windows come from `app.core.time.day_bounds` for the requested local dates.
- Web active-seconds pair `tab_focused` with the next terminator, clamp each session to 1800s, and use a 30s grace when no terminator arrives. Android pairs `app_focused` → `app_blurred`. The open/close grouping rule lives once in `sessions.group_sessions`; the window arithmetic lives once in `rollups.iter_paired_sessions`, exposed to other domains as `sessions.session_seconds`. The rollup, `by_hour`, and Planner segment spans all project from that seam, so a session is drawn no longer than it is counted (segments are clamped to 1800s too). Mental's plan-vs-reality overlay imports only `wellbeing.sessions`; it shares the boundaries but keeps raw labels (see that domain's README).
- `POST /events` devices also enroll for FCM through notifications' `/device/enroll`, which reuses `get_device_from_token`.
- Device tokens now also authenticate **all** Conversation routes (`/api/conversation/*`) via the shared `authenticate_device` verifier (ADR-0029). This is a deliberately accepted blast radius: a device token (including the Chrome extension's) is a full-user bearer credential with no expiry or platform scope, so a revoked device immediately loses Conversation access. Device-scoping/audience is a follow-up, not part of this change.
- Emits the `wellbeing` effect on ingest, tracked-domain upsert/delete, device revoke, link generation/exchange, and wipe.
- **Pause switch (#557).** Each tracked item carries `pause_enabled` (default true), set through the same `POST /domains` upsert and returned on every tracked-item response. It only decides whether mental's focus pause shows for that app or site during a focus block; it never affects ingest. "Used for work" is the existing category `professional`, which never pauses whatever `pause_enabled` says: there is no separate column.
- **Wipe reaches pauses without importing mental.** `wipe_user_data` deletes devices through `app.core.purge.delete_with_dependents`, which deletes every row that FKs a device first. Mental's focus pauses (`mental_focus_pauses.device_id`, `ON DELETE CASCADE` for databases that enforce it) go with their device; SQLite here does not enforce cascades, so the purge seam is what actually removes them.

## Frontend

- `frontend/src/components/WellbeingPanel.tsx` (Settings), `widgets/WellbeingToday.tsx`, `api/wellbeing.ts`. The day plan still carries `digital_wellbeing` (segments + focus summary), but the web Planner no longer renders it: the distraction overlay and Focus today rail card were removed; the Focus page (`/focus`, #557) is that distraction view.
- Client apps: `mobile/android-wellbeing-app/`, `extension/`.

## Tests

- `backend/tests/test_wellbeing_ingest.py`, `test_wellbeing_ingest_perf.py`, `test_wellbeing_rollups.py`, `test_wellbeing_session_pairing.py` (seam edge cases and wellbeing/overlay boundary parity), `test_wellbeing_summary.py`, `test_wellbeing_linking.py`, `test_wellbeing_wipe.py`, `test_narration_wellbeing.py`, `test_weekly_summary_wellbeing.py`.
- `backend/tests/domains/test_wellbeing_android.py`.
