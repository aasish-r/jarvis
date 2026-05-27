# Phase 8: Google Calendar OAuth (Read-Only) - Context

**Gathered:** 2026-05-21
**Status:** Ready for planning

<domain>
## Phase Boundary

Ship the first OAuth integration in Jarvis: connect a Google account, multi-pick which calendars Jarvis honors, read events reliably (read-through, no cache), and surface explicit reauth UX everywhere the user might trust GCal data. 8 GCAL requirements (GCAL-01..08) land here.

**In scope:**
- OAuth2 connect flow with `calendar.readonly` scope (consent → code → token exchange)
- Per-user token storage with at-rest encryption
- Multi-calendar picker in Settings (default = primary + owner-role calendars)
- Read-through `events.list` per selected calendar (fan-out across selected calendar IDs)
- All-day vs timed event handling (`date` vs `dateTime`); cancelled-event filtering
- Reauth-required state lifecycle (`invalid_grant` → `status='reauth_required'` → banner)
- Daily background ping (APScheduler) to detect token death within 24h
- Reauth banner on Today + (stub for) Planner + Settings
- paper.design Paper-MCP review for Settings panel + reauth banner
- Disconnect flow (revoke local creds; planner falls back to no-calendar mode)

**Out of scope (explicitly):**
- Writing to Google Calendar (read-only scope only — PITFALLS #15)
- syncToken-based incremental cache / `gcal_events` table (PITFALLS #4 — read-through is the v2.0a baseline)
- Push notifications via GCal Watch API (deferred — see Deferred Ideas)
- Caching events on disk in any form
- Time-block creation, planner UI, AI day-plan, Telegram replan (later phases 9–12)
- Full Google OAuth verification submission (unverified "In production" is sufficient for self-host)

</domain>

<decisions>
## Implementation Decisions

### Token death detection
- **D-01:** **Daily APScheduler ping job** — once per day, ping `events.list?maxResults=1` for each connected user. On `RefreshError`/`invalid_grant`, flip `gcal_connections.status = 'reauth_required'` and short-circuit further reads. Detection lag ≤ 24h regardless of user activity.
- **D-02:** **Lazy detection still applies** — every `events.list` call inside a request path also catches `RefreshError` and flips status. The cron is a safety net, not the only mechanism.
- **D-03:** **APScheduler is introduced in this phase.** First scheduler infra in the project. Pulls v2.0b's planned scheduler dependency forward by one milestone, but only the GCal-ping job is registered — not slot notifications, not other crons. Configured in `app/main.py` startup hook with a single registered job.

### OAuth library
- **D-04:** **Official Google stack:** `google-auth`, `google-auth-oauthlib`, `google-api-python-client`. Battle-tested for `RefreshError` classification and token exchange. Adds three deps to `backend/pyproject.toml`. Sets the pattern for any future Google integration.
- **D-05:** **All Google API access goes through a single boundary module** `app/domains/gcal/client.py` (mirrors `wellbeing.summary()` pattern). No `googleapiclient` imports outside this module.

### Read strategy
- **D-06:** **Read-through, no cache** — every planner-page render (later phases) calls `events.list` fresh per the day's `timeMin`/`timeMax`. No `gcal_events` table. Single-user traffic, GCal quota is generous (1M req/day project-wide). PITFALLS Pitfall 4 + Tech-Debt table both endorse this for v2.0a.
- **D-07:** **Multi-calendar fan-out** — for users with multiple connected calendars (e.g., work + personal), `gcal.list_events_for_day(user_id, date)` iterates over the user's selected `gcal_calendar_ids` and merges results. Each call is one `events.list` per calendar with `singleEvents=true&orderBy=startTime`.
- **D-08:** **Day-window derivation uses `today(db, user_id)` from Phase 5.** `timeMin`/`timeMax` are computed from the user's tz-aware day bounds. PITFALLS #2 (timezone) is closed by this.
- **D-09:** **Event filtering happens server-side (in `gcal/client.py`):** drop `status=cancelled`; preserve `start.date` (all-day) vs `start.dateTime` (timed) distinction in the returned shape. Downstream callers receive a normalized `GCalEvent` dict, not raw API JSON.

### Token storage
- **D-10:** **Encrypt refresh tokens at rest with Fernet.** Key derived from `JWT_SECRET` via HKDF with `'gcal'` salt. Adds `cryptography` to backend deps (transitive in many existing deps but adding explicit). Plaintext refresh tokens never persist to disk; SQLite backups don't leak calendars.
- **D-11:** **Access tokens are NOT persisted** — they're short-lived (1 hour) and re-minted on demand by the OAuth library from the encrypted refresh token. Persisting only the refresh token narrows the leak surface.
- **D-12:** **Per-user storage row** — new `gcal_connections` table with `user_id`, `email` (Google account email), `refresh_token_encrypted`, `status` (`active` | `reauth_required` | `revoked`), `connected_at`, `last_refreshed_at`, `last_pinged_at`. One row per user (single-user app today, but schema is per-user).

### OAuth client config
- **D-13:** **Per-deployment OAuth client.** Two GCP-side OAuth client IDs: one for prod (`https://jarvis-assist.help/auth/google/callback`), one for local dev (`http://localhost:8000/auth/google/callback`). PITFALLS Security #4 — one compromised deployment doesn't compromise the other.
- **D-14:** **Config via env vars:** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`. Production secrets land in GCP Secret Manager (matches existing pattern in `deploy/terraform/secrets.tf`).
- **D-15:** **Move consent screen to "In production" (unverified) before user-facing release.** Eliminates the 7-day refresh-token expiry trap (PITFALLS #1, #15). Document the move in the deploy runbook. Verification submission is deferred — unverified is acceptable for self-host (Google shows a warning the user clicks past once).

### Calendar picker UX
- **D-16:** **Default selection on first connect: primary + owner-role calendars on; reader/subscribed off.** Uses `accessRole` from `calendarList.list`. Filters out holiday/birthday/shared subscribed lists by default. User can toggle any calendar later.
- **D-17:** **Inline `GoogleCalendarPanel` in Settings** — added as the 4th panel after `WellbeingPanel`. Mirrors `WellbeingPanel`'s structure (heading, status, controls). Displays connection status, connected email, list of all the user's calendars with checkboxes (name + native GCal color swatch), Save button, Disconnect button.
- **D-18:** **No first-connect modal.** OAuth callback returns to Settings with the picker already populated and primary+owner pre-selected. User can adjust and Save without leaving the page.

### Reauth banner placement
- **D-19:** **Banner appears on three surfaces:** (1) Today page (top), (2) Planner page when built (Phase 10 — stub the banner system here), (3) Settings GoogleCalendarPanel. PITFALLS #1: "any planner-adjacent surface shows a reconnect banner." Today narration may consult GCal in later phases — banner there is preventive.
- **D-20:** **Banner copy:** "Reconnect Google Calendar — your authorization expired. Jarvis isn't reading your meetings." Single CTA: "Reconnect" → restarts OAuth flow.
- **D-21:** **Empty `events.list` is NEVER conflated with `reauth_required`.** A 200-with-empty-items response is "user has no events" — render the day as truly empty. Only an explicit `RefreshError`/401 from token refresh flips status. PITFALLS Pitfall 1 directly.

### API surface (single boundary)
- **D-22:** **Public boundary functions in `app/domains/gcal/service.py`:**
  - `connect(user_id, code) → GCalConnection` (OAuth callback handler)
  - `disconnect(user_id) → None` (deletes `gcal_connections` row)
  - `list_calendars(user_id) → list[GCalCalendar]` (for the picker)
  - `set_selected_calendars(user_id, calendar_ids) → None`
  - `list_events_for_day(user_id, date) → list[GCalEvent]` (the read-through boundary used by Phase 9+)
  - `get_connection_status(user_id) → ConnectionStatus` (drives banners)
- **D-23:** **No cross-domain writes.** `gcal/` reads only; the planner domain (Phase 9) is the consumer. Domain isolation rule preserved.

### UI design
- **D-24:** **Paper MCP review BEFORE coding** for: (a) GoogleCalendarPanel connected/disconnected/reauth states, (b) reauth banner. GCAL-08 + project rule.

### Claude's Discretion
- Exact APScheduler config (BackgroundScheduler vs AsyncIOScheduler — likely AsyncIO given uvicorn's loop)
- Cron schedule expression (recommend: daily at 04:00 UTC = pre-dawn IST per memory `project_production_domain.md`)
- Exact HKDF salt + key derivation parameters
- Whether `gcal_calendars` table caches the user's calendar list (with `accessRole`, `color`) or always fetches from `calendarList.list` on Settings page render — recommend a small `gcal_calendars` table refreshed on connect/save to avoid an extra round-trip on every Settings open
- React Query key shape for connection status + calendar list
- Disconnect flow: confirm modal vs single-click

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 8: Google Calendar OAuth (Read-Only)" — goal, success criteria, dependency on Phase 5
- `.planning/REQUIREMENTS.md` §"Google Calendar" — GCAL-01 through GCAL-08
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — paper.design Paper MCP rule for UI phases

### Critical risk research
- `.planning/research/PITFALLS.md` §"Pitfall 1" — silent token death (project-killer); §"Pitfall 4" — cancelled events (read-through guidance); §"Pitfall 15" — scope creep; §"Integration Gotchas" rows 1–6 (OAuth + Calendar API gotchas); §"Security Mistakes" (token leak prevention); §"UX Pitfalls" (event-shown-vs-meeting cues for Phase 10 prep)

### Prior phase context
- `.planning/phases/05-timezone-foundation/05-CONTEXT.md` — `today(db, user_id)` helper, `app/core/time.py::day_bounds()` MUST be used to derive `timeMin`/`timeMax`
- `.planning/phases/06-tasks-ui/06-CONTEXT.md` — Settings page convention for adding new panels (alongside WellbeingPanel)

### External docs (Google)
- https://developers.google.com/calendar/api/guides/overview — recurring events, sync vs full-list, all-day vs timed event format
- https://developers.google.com/identity/protocols/oauth2/web-server — server-side OAuth2 flow with refresh tokens
- https://developers.google.com/identity/protocols/oauth2#expiration — refresh token expiration, Testing-vs-Production publishing status, 7-day rule
- https://developers.google.com/calendar/api/v3/reference/events/list — `singleEvents`, `orderBy`, `timeMin`/`timeMax`, `status=cancelled` semantics
- https://developers.google.com/calendar/api/v3/reference/calendarList/list — `accessRole` field used to filter owner vs reader calendars

### Existing code (patterns to mirror)
- `backend/app/domains/wellbeing/service.py` — single-boundary read pattern (`wellbeing.summary()`)
- `backend/app/domains/wellbeing/router.py` — domain router structure with paired `linking.py` / `auth.py` / `models.py`
- `backend/app/domains/wellbeing/linking.py` — pairing-code lifecycle (NOTE: pattern differs from OAuth — do NOT copy, this is here as anti-pattern reference per PITFALLS #1)
- `backend/app/domains/telegram/client.py` — `httpx.AsyncClient` external API client (alternative to Google SDK if D-04 ever revisited)
- `backend/app/core/auth/service.py` — bcrypt, JWT, secret-handling patterns
- `backend/app/config.py` — pydantic-settings env var loading; add `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` here
- `backend/app/core/time.py` — `today()`, `day_bounds()` helpers (Phase 5)
- `backend/app/main.py` — FastAPI app + middleware; APScheduler startup hook lands here (D-03)
- `backend/alembic/` — migration pattern; new revision creates `gcal_connections` (and optionally `gcal_calendars`)
- `frontend/src/pages/Settings.tsx` — three-panel composition; add `GoogleCalendarPanel` as 4th
- `frontend/src/components/WellbeingPanel.tsx` — panel structure, status display, action buttons
- `frontend/src/components/TelegramLink.tsx` — connect/disconnect UX pattern
- `frontend/src/api/client.ts` — axios + JWT interceptor; new `frontend/src/api/gcal.ts` module follows existing `tasks.ts`/`fitness.ts` shape

### Conventions
- `CLAUDE.md` (root) — paper.design source of truth for UI; LLM rule (irrelevant here, no LLM in Phase 8); domain isolation
- `frontend/CLAUDE.md` — React 19, TypeScript strict, Tailwind for all styling
- `backend/CLAUDE.md` (if exists) — async SQLAlchemy, request-scoped sessions

### Memory (locked feedback)
- `feedback_fail_loud_not_silent.md` — empty-vs-failure distinction (drives D-21)
- `feedback_feature_infra_pairing.md` — backend feature with secrets/IAM MUST ship with matching terraform; this phase needs `GOOGLE_OAUTH_*` in `deploy/terraform/secrets.tf` + `deploy/scripts/load-env.sh`
- `reference_gcs_v4_signing_on_gce.md` — referenced as anti-pattern context (don't reuse this signing approach for OAuth tokens; OAuth uses Google's own refresh flow)
- `feedback_caddyfile_deploy_gotcha.md` — if the OAuth callback URL changes Caddy config, use `make caddy-deploy` not `make deploy`

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **WellbeingPanel pattern** — `frontend/src/components/WellbeingPanel.tsx` is the closest precedent: a Settings-page panel with status, action buttons, list of items. GoogleCalendarPanel follows this shape exactly.
- **Domain folder layout** — `backend/app/domains/wellbeing/` shows the canonical 5-file split (`models.py`, `schemas.py`, `service.py`, `router.py`, plus a domain-specific `linking.py`). For gcal: replace `linking.py` with `client.py` (the Google API boundary).
- **Async SQLAlchemy patterns** — every existing domain demonstrates `db.execute(select(...).filter_by(user_id=user_id))` + `await db.flush()`. Reuse verbatim.
- **Pydantic-settings env var loading** — `backend/app/config.py` is the single place `GOOGLE_OAUTH_*` env vars register.
- **Alembic migrations** — `backend/alembic/versions/` has examples of `op.create_table(...)` with the project's column conventions (`user_id` FK, `created_at`/`updated_at` from `Base`).
- **React Query patterns** — `useWeekTasks`, `useFitnessDashboard` show the hook-around-API-call shape for `useGCalConnection()` + `useGCalCalendars()`.
- **`today()` / `day_bounds()` from Phase 5** — `app/core/time.py` is the single source for tz-aware day windows. `events.list` `timeMin`/`timeMax` derived from this.

### Established Patterns
- **Single-boundary read contract** — `wellbeing.summary()` is the precedent. `gcal.list_events_for_day(user_id, date)` MUST be the only way other domains read calendar data.
- **Per-user data scoping** — every query starts with `user_id`. `gcal_connections` and the future `gcal_calendars` follow.
- **Routers thin, services fat** — `router.py` validates Pydantic input, calls `service.py`, returns response. No raw DB calls in routers.
- **Status enum lifecycle** — wellbeing has `pending` → `active` → `revoked` lifecycle; gcal mirrors with `active` → `reauth_required` → `revoked` (or simply deleted-row for revoked).
- **No barrel `__init__.py` exports** — import directly from module: `from app.domains.gcal.service import list_events_for_day`.
- **Test layout** — `backend/tests/test_<domain>.py`; mock the Google API at the `googleapiclient` boundary, not at httpx level.

### Integration Points
- **Phase 5 helper:** `gcal.list_events_for_day` calls `today(db, user_id)` (or `day_bounds`) — never `date.today()` or `datetime.utcnow()`.
- **Phase 9 (next consumer):** `planner.compute_day(user_id, date)` will call `gcal.list_events_for_day(user_id, date)` as one of its inputs.
- **APScheduler startup hook:** registered in `app/main.py` lifespan. The single registered job calls `gcal.service.ping_all_connections(db)`.
- **OAuth callback route:** `GET /auth/google/callback?code=...&state=...` — new router under `app/domains/gcal/router.py`. Validates `state` (CSRF), exchanges `code` for tokens, calls `service.connect(...)`.
- **Frontend reauth banner:** new `frontend/src/components/GCalReauthBanner.tsx`, rendered conditionally on Today + (stub) Planner + Settings panels. Driven by `useGCalConnection()` query that returns `{ status: 'active' | 'reauth_required' | 'disconnected' }`.
- **Terraform:** new secrets in `deploy/terraform/secrets.tf` (`google_oauth_client_id`, `google_oauth_client_secret`); update `deploy/scripts/load-env.sh` to fetch them.

</code_context>

<specifics>
## Specific Ideas

- **"Token needs to be stored per user"** — explicit user requirement, locks D-12 (per-user `gcal_connections` row).
- **"User might need to check events from multiple calendars like work and personal"** — explicit user requirement, drives D-07 multi-calendar fan-out and D-16 owner-role default (work + personal calendars are typically owner-role).
- **"Can extend to listen to events from gcal if schedule changes"** — captured as Deferred Idea (Watch API push notifications), not in scope for v2.0a.
- Daily background ping is preferred over lazy-only — surfaces token death even during idle periods.
- Official Google SDK preferred over hand-rolled httpx — first OAuth in the project, set the pattern correctly.
- "In production" consent screen is the deploy-runbook deliverable, not a code deliverable — but the runbook update lands in this phase.

</specifics>

<deferred>
## Deferred Ideas

- **GCal Watch API push notifications** — user-suggested: "can extend to listen to events from gcal if schedule changes." Requires an external HTTPS push endpoint, channel registration, renewal cron. Defer to v2.0b or v2.1; read-through reads are sufficient for v2.0a.
- **`gcal_events` cache table with syncToken incremental sync** — defer until quota or perf actually bites. PITFALLS #4 explicitly endorses read-through for v2.0a.
- **Full Google OAuth verification submission** — defer indefinitely; "In production / unverified" is sufficient for self-hosted single-user app. The user clicks past the warning once; refresh tokens then live indefinitely.
- **Per-user Fernet key (vs. global JWT_SECRET-derived)** — defer until multi-user / multi-tenant requirement appears.
- **Slot notifications + service-worker scheduling** — explicitly v2.0b territory (PITFALLS #11). APScheduler arrives in this phase but only for the GCal ping job; no notification-firing infrastructure.
- **Write to GCal (e.g., create event from Jarvis)** — out of scope for v2.0a entirely; calendar.readonly only.
- **Cross-extension AI grounding from GCal events** (e.g., narration mentions "you have a 2pm meeting") — possible in later phases via the `gcal.list_events_for_day` boundary; not part of Phase 8.

</deferred>

---

*Phase: 8-Google Calendar OAuth (Read-Only)*
*Context gathered: 2026-05-21*
