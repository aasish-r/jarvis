# GCal domain

Google Calendar integration: OAuth connection lifecycle, calendar selection, read-through event fetches that feed the day plan, and the cached daily busy/free rollup the coach reads instead of paying a live call per question (#169). This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `GCalConnection` (one per user, Fernet-encrypted refresh token, plus the busy-cache freshness columns), `GCalCalendar` (selected calendar rows), and the busy rollup: `GCalBusyDay` (one row per user-local day) + `GCalBusyInterval` (clipped busy intervals, no calendar content).
- `client.py` — the **only** module allowed to import `googleapiclient` / `google_auth_oauthlib`; owns the read-only scope, OAuth helpers, paginated event/calendar reads, and normalization.
- `crypto.py` — Fernet key derived from `settings.jwt_secret` via HKDF; encrypt/decrypt refresh tokens.
- `service.py` — public domain boundary (D-22): connect/disconnect, calendars, `list_events_for_day`, busy-cache sync/read, status, daily ping, OAuth state JWT.
- `busy.py` — pure busy/free bucketing: the sync window, retention/staleness policy constants, local-day clipping, interval union, and the `BusyDay`/`BusyInterval` read types. No DB and no network, so the arithmetic is unit-testable on its own.
- `schemas.py` — `GCalConnectionStatus`, `GCalCalendarResponse`, `GCalCalendarSelection`, `GCalEventResponse`.
- `router.py` — exports `router` (`/api/gcal`) and `oauth_callback_router` (`/auth/google/callback`, no `/api` prefix to match the GCP-registered redirect).

## Model and invariants

- `GCalConnection` is unique per `user_id` (`uq_gcal_connections_user_id`). `status` is one of `active | reauth_required | revoked | disconnected`; code writes `active` on connect and `reauth_required` on refresh failure, and reports `disconnected` when no row exists.
- `refresh_token_encrypted` is the only persisted credential. Access tokens are minted on demand by `Credentials.refresh()` and never stored.
- `GCalCalendar` is unique per `(user_id, google_calendar_id)`; `selected` defaults on for primary or owner/writer calendars (`is_default_selected`).
- Refresh-token key rotation is out of scope: rotating `JWT_SECRET` makes stored tokens undecryptable and forces reconnect.
- OAuth CSRF uses a short-lived (5 min) signed state JWT (`make_oauth_state` / `verify_oauth_state`), not a stateful row.
- `gcal_busy_days` is unique per `(user_id, local_date)` (`uq_gcal_busy_days_user_date`); row existence means "this day was synced" (an empty day has `busy_seconds = 0`), and `timezone` records the zone that defined the bucket.
- `gcal_busy_intervals` stores only `starts_at`/`ends_at` (naive UTC, clipped to that local day), `all_day`, and the `(source_calendar_id, source_event_id)` identity — **never titles or descriptions**. Unique per `(user_id, local_date, source_calendar_id, source_event_id)`.
- `gcal_connections.cache_synced_at` is stamped only after a successful full-window sync; `cache_sync_error` keeps the last failure. A failed sync never touches the last success, so reads degrade to `stale` on their own.

## Endpoints

- `GET /api/gcal/connect` — returns the Google consent `auth_url` as JSON (the browser navigation cannot carry the bearer token).
- `GET /auth/google/callback` — exchanges `code`, then 302-redirects to `/settings?gcal=...`; never honors a `next` param (open-redirect defense).
- `GET /api/gcal/connection` / `DELETE /api/gcal/connection` — status and disconnect.
- `GET /api/gcal/calendars` / `PUT /api/gcal/calendars/selection` — picker rows and selected-set update.

## Behavior and gotchas

- `list_events_for_day` returns `[]` (never raises) when the connection is missing or not `active`; only a caught `GCalReauthRequired` flips status to `reauth_required`. Empty list ≠ needs reauth (D-21).
- Reads are read-through, not synced: events are fetched live for the user's day bounds across each selected calendar and merged.
- Emits Effect `gcal` on connect, disconnect, and calendar-selection change.
- Cross-domain read: `planner/compute_day.py` calls `list_events_for_day` to overlay external events.
- `core/scheduler.py` runs `ping_all_connections` daily; it always stamps `last_pinged_at`, even on failure ("we tried today"). Each connection is pinged for that user's local day (`app.core.time.today`), not a shared UTC date.
- All-day `end.date` from Google is exclusive; renderers must subtract a day for display.

## Cached busy/free rollup (#169)

- `sync_busy_for_user(db, user_id)` reloads the window of user-local days `[today-7, today+21]` with one paginated `events.list` per selected calendar, then **replaces the whole window atomically**: window rows are deleted and reinserted, so re-running with unchanged input is idempotent per day. `local_date` is injectable for tests.
- Days with no events still get a `gcal_busy_days` row. That is how a reader tells "synced and genuinely free" from "never fetched".
- `busy_seconds`/`event_count` are the daily rollup; `busy_seconds` is the **union** of the day's intervals (overlapping meetings are not double-counted). An event crossing local midnight produces one clipped interval per day it touches; an all-day event covers whole local days and is flagged `all_day` for consumers that want to treat full-day commitments separately.
- Retention is 90 local days (`RETENTION_DAYS`); `purge_expired_busy_cache` runs on every sync, so it is enforced even when the Google fetch fails.
- `read_busy_for_day(db, user_id, d)` is the coach seam and **never calls Google**. Its status is the contract: `ok` (active + cached + last success ≤ 26h), `stale` (cached but older than 26h, intervals still returned with the caveat), `unknown` (never synced / outside the window / timezone changed since sync), `disconnected`, `reauth_required`, `revoked`. Only `ok` may be read as "the coach knows this calendar"; everything else is **unknown, never free**. Intervals come back tz-aware in the user's local zone (`core.time.user_tz`), per the user-local clock contract.
- Cache is invalidated whenever its premise changes: `connect`, `disconnect`, and `set_selected_calendars` all clear it (the last also nulls `cache_synced_at`). The next scheduled sync repopulates the window.
- `core/scheduler.py` runs `gcal_busy_sync` every 6h (`10 */6 * * *`) → `sync_all_connections`; per-user failures are swallowed and logged. The connection is not warmed on OAuth connect, so after connecting a read is `unknown` until the first scheduled sync.
- Correctness limits v1: every non-cancelled event counts as busy — `transparency=free`, declined invites, and out-of-office state are not filtered (the normalizer does not expose them). Free-block consumers (#197) must treat the rollup as "committed events", not RSVP state.
- The planner's day overlay still uses the live `list_events_for_day`; converting it to the cache is #197's call.

## Frontend

- `frontend/src/api/gcal.ts`, `hooks/useGCalConnection.ts`, `hooks/useGCalCalendars.ts`.
- `frontend/src/components/GCalReauthBanner.tsx`, `GoogleCalendarPanel.tsx`, `OAuthCallbackToast.tsx`; consumers in `pages/Settings.tsx` and `pages/Planner.tsx`.

## Tests

- `backend/tests/domains/test_gcal_client.py`, `test_gcal_service.py`, `test_gcal_crypto.py`, `test_gcal_oauth_flow.py`, `test_gcal_scheduler.py`, `test_gcal_logging_filter.py`
- Busy cache: `test_gcal_busy.py` (persistence, idempotency, clipping/timezone, read status matrix, failure/stale, invalidation, retention) and `test_gcal_busy_migration.py` (up/down on a scratch DB).
