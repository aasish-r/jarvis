# Phase 8: Google Calendar OAuth (Read-Only) - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-21
**Phase:** 8-Google Calendar OAuth (Read-Only)
**Areas discussed:** Token death detection + library choice, Read-through vs cache strategy, Refresh token storage / encryption + OAuth client config, Calendar picker UX + reauth banner placement

---

## Token death detection

| Option | Description | Selected |
|--------|-------------|----------|
| Lazy on every GCal read | Wrap refresh in try/except per call. No new infra. Detection only when user opens planner. | |
| Add APScheduler + daily ping job | Daily cron pings `events.list?maxResults=1` per connected user. Detects within 24h regardless of usage. | ✓ |
| Lazy + on-startup periodic check | Lazy + one-shot check per FastAPI startup. | |

**User's choice:** APScheduler + daily ping
**Notes:** Pulls v2.0b's planned scheduler infra forward by one milestone, but only one job is registered (GCal token health). Lazy detection still applies as belt-and-suspenders.

---

## OAuth library

| Option | Description | Selected |
|--------|-------------|----------|
| Official Google stack (google-auth + google-auth-oauthlib + google-api-python-client) | Battle-tested for `RefreshError` classification. | ✓ |
| Custom httpx flow | Hand-roll OAuth + events.list. Matches existing telegram client pattern but more code to own. | |
| Authlib | Generic OAuth library; useful if other OAuth integrations land later. | |

**User's choice:** Official Google stack
**Notes:** First OAuth in project — set the pattern correctly. Single boundary module `app/domains/gcal/client.py` will own all `googleapiclient` imports.

---

## Read strategy

| Option | Description | Selected |
|--------|-------------|----------|
| Read-through, no cache | events.list fresh per render. PITFALLS-recommended for v2.0a. | ✓ |
| Read-through + per-render in-memory cache | Cache (date → events) within one HTTP request. | |
| syncToken incremental cache | Local `gcal_events` table + sync. PITFALLS calls premature. | |

**User's choice:** Read-through, no cache
**Notes:** User added two requirements: (1) tokens must be stored per user (locks D-12); (2) "can extend to listen to events from gcal if schedule changes" — captured as Deferred Idea (GCal Watch API), not in v2.0a scope. User explicitly noted multi-calendar reads (work + personal) — drives D-07 fan-out and D-16 owner-role default.

---

## Token storage

| Option | Description | Selected |
|--------|-------------|----------|
| Encrypt with Fernet key derived from JWT_SECRET (HKDF) | Plaintext never on disk. Adds `cryptography` dep. | ✓ |
| Plaintext in SQLite | Trust GCP disk encryption. PITFALLS Security #2 says never. | |
| Per-user Fernet key (JWT_SECRET + user_id) | Stronger; overkill for single-user today. | |

**User's choice:** Fernet derived from JWT_SECRET
**Notes:** Per-user variant deferred (CONTEXT Deferred Ideas).

---

## OAuth client config

| Option | Description | Selected |
|--------|-------------|----------|
| Per-deployment OAuth client | Separate GCP client IDs for prod and localhost. PITFALLS Security #4. | ✓ |
| Single shared client with multiple redirect URIs | Simpler config; one compromise = all environments. | |

**User's choice:** Per-deployment OAuth client
**Notes:** Two GOOGLE_OAUTH_CLIENT_ID env vars; prod secrets land in GCP Secret Manager (matches existing `deploy/terraform/secrets.tf` pattern).

---

## Consent screen status

| Option | Description | Selected |
|--------|-------------|----------|
| Move to "In production" (unverified) before release | Removes 7-day refresh-token expiry. User clicks past warning once. | ✓ |
| Stay in Testing; rely on weekly reauth | Token death every 7 days; user re-clicks consent weekly forever. | |
| Pursue full OAuth verification | Privacy policy, security review. Days-to-weeks. Overkill for self-host. | |

**User's choice:** "In production" (unverified)
**Notes:** Deploy runbook update is the deliverable, not code. Lands in this phase.

---

## Picker default

| Option | Description | Selected |
|--------|-------------|----------|
| Primary calendar only | Conservative; user opts in to others. | |
| All calendars on by default | Captures everything but pulls in noise (holidays, shared lists). | |
| Primary + owner-role calendars on; reader/subscribed off | Uses `accessRole`. Filters out subscribed lists by default. | ✓ |

**User's choice:** Primary + owner-role
**Notes:** Aligns with the user's "work + personal" use case — both are typically owner-role calendars; holiday/shared birthday lists are reader/subscribed and stay off by default.

---

## Picker UI placement

| Option | Description | Selected |
|--------|-------------|----------|
| Inline GoogleCalendarPanel in Settings | 4th panel after WellbeingPanel. Mirrors existing pattern. | ✓ |
| First-connect modal then editable from Settings | Heavier; better first-run focus. | |
| Settings only + banner prompts first-time picker visit | Forces explicit selection but extra friction. | |

**User's choice:** Inline GoogleCalendarPanel
**Notes:** OAuth callback returns straight to Settings with picker populated and primary+owner pre-selected.

---

## Reauth banner placement

| Option | Description | Selected |
|--------|-------------|----------|
| Today + Planner (when built) + Settings | Anywhere user might trust GCal data. PITFALLS #1. | ✓ |
| Settings only | Lower-touch; user has to go check. | |
| Global app banner | Maximum visibility; annoying for non-planner pages. | |

**User's choice:** Today + Planner + Settings
**Notes:** Planner is built in Phase 10 — banner system is stubbed in Phase 8 and consumed by Phase 10.

---

## Claude's Discretion

- Exact APScheduler config (BackgroundScheduler vs AsyncIOScheduler — likely AsyncIO for uvicorn loop)
- Cron schedule expression (recommend daily at 04:00 UTC = pre-dawn IST)
- Exact HKDF salt + key derivation parameters
- Whether `gcal_calendars` table caches the user's calendar list locally vs always fetching from `calendarList.list` on Settings render
- React Query key shape for connection status + calendar list
- Disconnect flow: confirm modal vs single-click

## Deferred Ideas

- GCal Watch API push notifications (user-suggested follow-up)
- `gcal_events` cache table with syncToken incremental sync
- Full Google OAuth verification submission
- Per-user Fernet key (vs global JWT_SECRET-derived)
- Slot notifications + service-worker scheduling (v2.0b)
- Write-to-GCal (out of scope for v2.0a entirely)
