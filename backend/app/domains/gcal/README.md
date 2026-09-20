# GCal domain

Google Calendar integration: OAuth connection lifecycle, calendar selection, and read-through event fetches that feed the day plan. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `GCalConnection` (one per user, Fernet-encrypted refresh token) and `GCalCalendar` (selected calendar rows).
- `client.py` — the **only** module allowed to import `googleapiclient` / `google_auth_oauthlib`; owns the read-only scope, OAuth helpers, paginated event/calendar reads, and normalization.
- `crypto.py` — Fernet key derived from `settings.jwt_secret` via HKDF; encrypt/decrypt refresh tokens.
- `service.py` — public domain boundary (D-22): connect/disconnect, calendars, `list_events_for_day`, status, daily ping, OAuth state JWT.
- `schemas.py` — `GCalConnectionStatus`, `GCalCalendarResponse`, `GCalCalendarSelection`, `GCalEventResponse`.
- `router.py` — exports `router` (`/api/gcal`) and `oauth_callback_router` (`/auth/google/callback`, no `/api` prefix to match the GCP-registered redirect).

## Model and invariants

- `GCalConnection` is unique per `user_id` (`uq_gcal_connections_user_id`). `status` is one of `active | reauth_required | revoked | disconnected`; code writes `active` on connect and `reauth_required` on refresh failure, and reports `disconnected` when no row exists.
- `refresh_token_encrypted` is the only persisted credential. Access tokens are minted on demand by `Credentials.refresh()` and never stored.
- `GCalCalendar` is unique per `(user_id, google_calendar_id)`; `selected` defaults on for primary or owner/writer calendars (`is_default_selected`).
- Refresh-token key rotation is out of scope: rotating `JWT_SECRET` makes stored tokens undecryptable and forces reconnect.
- OAuth CSRF uses a short-lived (5 min) signed state JWT (`make_oauth_state` / `verify_oauth_state`), not a stateful row.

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

## Frontend

- `frontend/src/api/gcal.ts`, `hooks/useGCalConnection.ts`, `hooks/useGCalCalendars.ts`.
- `frontend/src/components/GCalReauthBanner.tsx`, `GoogleCalendarPanel.tsx`, `OAuthCallbackToast.tsx`; consumers in `pages/Settings.tsx` and `pages/Planner.tsx`.

## Tests

- `backend/tests/domains/test_gcal_client.py`, `test_gcal_service.py`, `test_gcal_crypto.py`, `test_gcal_oauth_flow.py`, `test_gcal_scheduler.py`, `test_gcal_logging_filter.py`
