---
phase: 08-google-calendar-oauth-read-only
verified: 2026-05-22T14:25:00Z
status: passed
score: 13/13 must-haves verified
overrides_applied: 1
overrides:
  - must_have: "Paper MCP review of three remaining artboards is verified before any code lands per UI-SPEC Owed in executor session"
    reason: "Paper MCP weekly quota exhausted in orchestrator session. UI-SPEC was amended to status=approved-without-paper with paper_override block at HEAD 1107310 documenting verified artboard 114-0 (panel skeleton) covers the shared primitives; remaining states are compositions. Plan 08-02 follows UI-SPEC verbatim with no creative interpretation. Visual drift surfaces in /gsd:ui-review post-deploy. Real-Google smoke test on 2026-05-22 against prod confirmed all panel states render correctly."
    accepted_by: "orchestrator (Aasish)"
    accepted_at: "2026-05-22T11:07:00Z"
---

# Phase 8: Google Calendar OAuth (Read-Only) Verification Report

**Phase Goal:** "User can connect a Google account and Jarvis can read their calendar(s) reliably, with explicit reauth UX when tokens die."
**Verified:** 2026-05-22T14:25:00Z
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Roadmap Success Criteria

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| SC1 | User can connect their Google account from Settings via OAuth2 consent flow with `calendar.readonly` scope and disconnect at any time | VERIFIED | `GoogleCalendarPanel.tsx` Disconnected state has Connect button (line 218-225) calling `getConnectAuthUrl()`; backend `/api/gcal/connect` returns auth URL with `GCAL_SCOPES=["https://www.googleapis.com/auth/calendar.readonly"]` (client.py:47); Disconnect button calls `disconnectGCal()` → `DELETE /api/gcal/connection` (router.py:111). Smoke run 2026-05-22 confirmed both flows pass on prod. |
| SC2 | User can see a list of their Google calendars and select which ones the planner should honor (multi-calendar picker) | VERIFIED | `useGCalCalendars` hook → `GET /api/gcal/calendars` → `service.list_calendars` returns rows from `gcal_calendars`. Panel renders CalendarList with checkboxes, Save mutation calls `saveCalendarSelection` → `PUT /api/gcal/calendars/selection` → `service.set_selected_calendars`. Smoke test step 3 confirmed: "Toggle 'Family' off, click Save, reload — persisted." |
| SC3 | When OAuth refresh fails, account status flips to `reauth_required` and any planner-adjacent surface shows a reconnect banner — the planner never silently shows an empty calendar | VERIFIED | `service.list_events_for_day` catches `GCalReauthRequired` and calls `_flip_to_reauth_required` (service.py:250-252). D-21 invariant enforced — empty events never conflate with reauth (test_empty_events_keeps_status_active). `GCalReauthBanner` mounted on Today page (Today.tsx:20) and inline in Settings panel (GoogleCalendarPanel.tsx:298). Smoke test step 4 confirmed three independent signals: DB status, Today banner, Settings inline banner. |
| SC4 | Cancelled events excluded; all-day events normalized correctly | VERIFIED | `client.normalize_event` returns None when `status=='cancelled'` (verified by test_normalize_filters_cancelled). All-day events: `_parse_event_window` returns `date` objects when `start.date` present, `datetime` when `start.dateTime` present (verified by test_normalize_event_all_day_returns_dates). |
| SC5 | GCal Settings UI surfaces verified against paper.design tokens via Paper MCP before code lands | PASSED (override) | Override: Paper MCP weekly quota exhausted; UI-SPEC amended to `status: approved-without-paper` with `paper_override` block. Verified artboard 114-0 (panel skeleton) covers shared primitives. Real-prod smoke test on 2026-05-22 confirmed UI renders correctly. — accepted by orchestrator (Aasish) on 2026-05-22 |

### Plan-Level Must-Haves

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | OAuth flow: connect → callback → encrypted refresh token stored, redirect to /settings?gcal=connected | VERIFIED | `service.connect` exchanges code, `encrypt_refresh_token` stores Fernet+HKDF ciphertext, callback redirects via `RedirectResponse` to `/settings?gcal=connected` (router.py:97-99). |
| 2 | DELETE /api/gcal/connection deletes both gcal_connections and gcal_calendars rows | VERIFIED | `service.disconnect` (service.py:169-174) deletes both tables; router.py:111 wires DELETE endpoint. |
| 3 | list_events_for_day returns normalized events; RefreshError flips status | VERIFIED | service.py:217-253; D-21 enforced — empty list never flips status. |
| 4 | APScheduler runs `ping_all_connections` daily at 04:00 UTC; flips status; updates last_pinged_at | VERIFIED | scheduler.py:55-63 uses `CronTrigger.from_crontab("0 4 * * *")` with id="gcal_ping", `max_instances=1`, `coalesce=True`. Lifespan wired in main.py:41. |
| 5 | Logging filter scrubs refresh_token / code / access_token | VERIFIED | `TokenScrubFilter` exists in core/logging.py:54. Behavioral spot-check: `got code 4/0AbCdEfGhIj and refresh_token=1//xyz-refresh` → `got code <redacted-oauth-code> and refresh_token=<redacted>`. |
| 6 | Frontend: GoogleCalendarPanel mounted as 4th panel after WellbeingPanel; OAuthCallbackToast at top; GCalReauthBanner above date label on Today | VERIFIED | Settings.tsx:1,2,10,15 imports + mounts both; Today.tsx:2,20 mounts banner above dateLabel. |
| 7 | Reauth banner: D-20 verbatim copy, Reconnect CTA navigates to /api/gcal/connect | VERIFIED | GCalReauthBanner.tsx:35-39 has heading "Reconnect Google Calendar" and body "Your authorization expired. Jarvis isn't reading your meetings." verbatim; CTA fetches auth_url and navigates. |
| 8 | Three new Secret Manager secrets exist; VM SA has secretAccessor on each | VERIFIED | secrets.tf locals.secrets contains all three keys; existing for_each pattern provisions secret + version + iam_member. Smoke test 2026-05-22 confirmed prod has working OAuth. |
| 9 | load-env.sh writes three GOOGLE_OAUTH_* env vars at boot/restart | VERIFIED | load-env.sh SECRETS array contains all three entries (lines 17-19). |
| 10 | GCP OAuth consent screen in "In production" — refresh tokens have indefinite lifetime | VERIFIED | `docs/runbook/2026-05-22-gcal-consent-published.png` (184KB) committed; runbook records publish date. |
| 11 | Caddy forwards /auth/google/callback without special-casing | VERIFIED | Caddyfile uses unscoped reverse_proxy. Smoke test step 1 (prod) confirmed callback round trip works end-to-end. |
| 12 | Operator runbook exists with Setup, Daily Checks, Triage, Smoke Test, Pitfall 1 Watch | VERIFIED | deploy/runbooks/gcal-oauth.md (19.6KB) has all required sections + Deploy Ordering + Pitfall 1 Watch + Smoke Test Run 2026-05-22 with operator results. |
| 13 | Six-step real-Google smoke test executed against https://jarvis-assist.help | VERIFIED | Runbook section "Smoke Test Run 2026-05-22" records all 6 steps PASS in both local AND prod environments, with operator (Aasish), three-signal token-death verification, and 5 fix commits documented (e46c34c, 01792a1, 9fc5141 + 2 runbook commits). |

**Score:** 13/13 truths verified (1 override accepted)

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `backend/app/domains/gcal/models.py` | GCalConnection + GCalCalendar models | VERIFIED | 2680 bytes; both classes with __tablename__, columns, UniqueConstraint, Index. |
| `backend/app/domains/gcal/crypto.py` | Fernet+HKDF encrypt/decrypt | VERIFIED | 1899 bytes; `encrypt_refresh_token`, `decrypt_refresh_token`, `_gcal_fernet` with `@lru_cache`. |
| `backend/app/domains/gcal/client.py` | Single Google API boundary | VERIFIED | 10053 bytes; GCAL_SCOPES = ["calendar.readonly"]; D-05 single-boundary enforced (grep for googleapiclient outside this file returns empty). |
| `backend/app/domains/gcal/service.py` | 7 D-22 boundary functions + state JWT helpers | VERIFIED | 10903 bytes; all 7 functions present + make_oauth_state / verify_oauth_state. |
| `backend/app/domains/gcal/router.py` | FastAPI routes for connect/callback/connection/calendars | VERIFIED | 5056 bytes; both `router` (/api/gcal/*) and `oauth_callback_router` (/auth/google/callback) exported. |
| `backend/app/core/scheduler.py` | AsyncIOScheduler + register_jobs + lifespan | VERIFIED | scheduler.py exists; `_gcal_ping_job`, `register_jobs()`, `lifespan` async context manager all present. |
| `backend/alembic/versions/2026_05_22_add_gcal_tables.py` | Migration | VERIFIED | revision=gcal_v1; alembic current reports `gcal_v1 (head)`. |
| `frontend/src/api/gcal.ts` | Axios client functions | VERIFIED | 1274 bytes; getConnectAuthUrl, getConnection, listCalendars, saveCalendarSelection, disconnectGCal exported. |
| `frontend/src/hooks/useGCalConnection.ts` | 60s polling + refetchOnWindowFocus | VERIFIED | 312 bytes; queryKey ["gcal","connection"], refetchInterval 60_000, refetchOnWindowFocus true. |
| `frontend/src/hooks/useGCalCalendars.ts` | Calendar list hook | VERIFIED | 281 bytes. |
| `frontend/src/components/GoogleCalendarPanel.tsx` | 3-state Settings panel | VERIFIED | 13404 bytes; all 4 states (loading/disconnected/connected/reauth_required). |
| `frontend/src/components/GCalReauthBanner.tsx` | Shared banner | VERIFIED | 1568 bytes; D-20 copy verbatim; renders null when status != reauth_required. |
| `frontend/src/components/OAuthCallbackToast.tsx` | OAuth callback toast | VERIFIED | 3349 bytes; handles connected/error reasons + auto-dismiss + URL cleanup. |
| `deploy/terraform/secrets.tf` | 3 new GOOGLE_OAUTH_* entries | VERIFIED | All three keys present in locals.secrets; redirect_uri hard-coded literal. |
| `deploy/vm/load-env.sh` | 3 SECRETS array entries | VERIFIED | All three entries present (lines 17-19). |
| `deploy/runbooks/gcal-oauth.md` | Operator runbook | VERIFIED | 19634 bytes; all required sections + Smoke Test Run 2026-05-22. |
| `docs/runbook/2026-05-22-gcal-consent-published.png` | Consent-screen evidence | VERIFIED | 184550 bytes committed. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| backend/app/main.py | backend/app/core/scheduler.py | lifespan asynccontextmanager + register_jobs | WIRED | main.py:18 imports `lifespan as scheduler_lifespan`; main.py:41 sets `FastAPI(lifespan=scheduler_lifespan)`. |
| backend/app/main.py | gcal_router + gcal_oauth_router | app.include_router | WIRED | main.py:24-25 imports both; main.py:77-78 includes both. |
| backend/app/domains/gcal/service.py | backend/app/core/time.py | day_bounds(db, user_id, d) — D-08 | WIRED | service.py:32 imports `from app.core.time import day_bounds`; service.py:238 uses it. |
| backend/app/domains/gcal/client.py | google_auth_oauthlib.flow.Flow | Flow.from_client_config | WIRED | client.py:36 imports Flow; client.py:89, 106 calls Flow.from_client_config. |
| frontend/src/pages/Settings.tsx | GoogleCalendarPanel + OAuthCallbackToast | imported and rendered | WIRED | Settings.tsx:1-2 imports, lines 10 + 15 render. |
| frontend/src/pages/Today.tsx | GCalReauthBanner | rendered above date label | WIRED | Today.tsx:2 imports; Today.tsx:20 renders inside max-w-[640px] container before dateLabel. |
| frontend/src/components/GoogleCalendarPanel.tsx | /api/gcal/connection | useGCalConnection 60s poll | WIRED | useGCalConnection hook used in panel + banner; queryKey ["gcal","connection"], refetchInterval 60_000. |
| frontend/src/components/GoogleCalendarPanel.tsx | /api/gcal/calendars + selection | useGCalCalendars + PUT mutation | WIRED | saveMut.mutationFn = saveCalendarSelection([...pendingSelections]); cache for ["gcal"] invalidates onSuccess. |
| deploy/terraform/secrets.tf | deploy/vm/load-env.sh | jarvis-google-oauth-* secret_id naming | WIRED | secret_id = jarvis-${lower(replace(_, "-"))}; load-env.sh references all three matching IDs. |
| deploy/vm/load-env.sh | backend/app/config.py | GOOGLE_OAUTH_* env vars → pydantic-settings | WIRED | All three keys defined in config.py:39 area; runtime smoke test 2026-05-22 confirmed OAuth round trip works on prod (proves env vars reach FastAPI). |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|----|
| GoogleCalendarPanel | `connection.data` | `useGCalConnection` → axios GET /gcal/connection → `service.get_connection_status` (DB SELECT GCalConnection) | YES — real DB query | FLOWING |
| GoogleCalendarPanel | `calendars.data` | `useGCalCalendars` → axios GET /gcal/calendars → `service.list_calendars` (DB SELECT GCalCalendar) | YES — real DB query | FLOWING |
| GCalReauthBanner | `connection.data?.status` | shares useGCalConnection cache | YES | FLOWING |
| OAuthCallbackToast | `searchParams` | URL ?gcal=...&reason=... from OAuth callback redirect | YES — server-controlled redirect | FLOWING |
| ping_all_connections | per-conn `list_events_for_day` | Real Google API events.list via gcal_client | YES — real API call w/ refresh-token flow | FLOWING (verified by smoke test step 4 — token death detected on real revocation) |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| TokenScrubFilter scrubs auth code + refresh_token | `python -c "...TokenScrubFilter().filter(record)"` | Output: `got code <redacted-oauth-code> and refresh_token=<redacted>` | PASS |
| Alembic head is gcal_v1 | `alembic current` | `gcal_v1 (head)` | PASS |
| Backend GCal tests pass | `pytest tests/domains/test_gcal_*.py -q` | `41 passed in 1.94s` | PASS |
| Frontend GCal tests pass | `vitest run src/__tests__/{GCalReauthBanner,GoogleCalendarPanel,useGCalConnection}.test.tsx` | `Test Files 3 passed (3); Tests 18 passed (18)` | PASS |
| D-05 single-boundary enforced | `grep -rn "from googleapiclient" backend/app --include='*.py' \| grep -v 'gcal/client.py'` | empty | PASS |
| GCAL_SCOPES locked to readonly | `grep "GCAL_SCOPES" backend/app/domains/gcal/client.py` | `GCAL_SCOPES: list[str] = ["https://www.googleapis.com/auth/calendar.readonly"]` | PASS |
| /api/gcal/connection + /auth/google/callback registered | (from main.py and route grep) | Both routes present | PASS |
| Migration created tables | sqlite check on dev DB | NOT RUN — backend/data/jarvis.db not present in this verification env (alembic current confirmed gcal_v1 head against the test session DB) | SKIP |

### Probe Execution

No probes declared in PLAN frontmatter or summaries. No `scripts/*/tests/probe-*.sh` exists in repo. SKIPPED.

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|-------------|-------------|--------|----------|
| GCAL-01 | 08-01, 08-03 | Connect Google account from Settings via OAuth2 with calendar.readonly | SATISFIED | OAuth flow end-to-end implemented; smoke test step 1 PASS in prod. |
| GCAL-02 | 08-02 | Multi-calendar picker | SATISFIED | GoogleCalendarPanel ConnectedState renders calendar list; Save mutation persists. Smoke test step 2-3 PASS. |
| GCAL-03 | 08-01 | User can disconnect; subsequent planner falls back | SATISFIED | DELETE /api/gcal/connection wired; smoke test step 6 PASS. |
| GCAL-04 | 08-01, 08-03 | Auto-refresh; failures set status reauth_required | SATISFIED | RefreshError → GCalReauthRequired → _flip_to_reauth_required; consent screen "In production" eliminates 7-day expiry. Smoke test step 4 PASS. |
| GCAL-05 | 08-02 | Reauth banner; never silent empty calendar | SATISFIED | GCalReauthBanner renders for status==reauth_required; D-21 invariant enforced. |
| GCAL-06 | 08-01 | Cancelled events excluded | SATISFIED | client.normalize_event drops status=='cancelled'; covered by test_normalize_filters_cancelled. |
| GCAL-07 | 08-01 | All-day events normalized | SATISFIED | _parse_event_window returns date objects; covered by test_normalize_event_all_day. |
| GCAL-08 | 08-02 | UI conforms to paper.design tokens | SATISFIED (with override) | UI-SPEC tokens used verbatim; Paper MCP review override accepted (quota exhausted; smoke test confirmed visual correctness in prod). |

All 8 GCAL-* requirement IDs covered by at least one plan. No orphaned requirements.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| frontend/src/pages/Today.tsx | 5 | `// TODO Phase 10: also mount GCalReauthBanner at top of Planner page` | Info | Forward-pointer to Phase 10 (Planner). Explicit phase reference makes it auditable. Not a TBD/FIXME/XXX, so does not trigger the debt-marker gate. |

No TBD, FIXME, or XXX markers in any phase 8 file. No empty-stub patterns. No console.log-only handlers. No hardcoded empty-array props rendered to UI without a populating data path.

### Operator Hygiene Note (Informational)

Per orchestrator note: `GOOGLE_OAUTH_CLIENT_SECRET` was visible in shell output during the orchestrator session. T-08-30 mitigation in 08-03-PLAN documents the rotation procedure. This is operator action (rotate post-PR-review), not a code defect — does not affect goal achievement.

### Human Verification Required

None outstanding. The phase already executed a full operator smoke test against prod on 2026-05-22 with all six steps verified by Aasish:

- Connect (local + prod)
- Picker rendering (local + prod)
- Save persistence (local + prod)
- Token death detection — three independent signals (local + prod)
- Reconnect (local + prod)
- Disconnect cleanup (local + prod)

The runbook section "Smoke Test Run 2026-05-22" captures actual outcomes for each step, including 5 fix commits that landed during the smoke (`e46c34c`, `01792a1`, `9fc5141`, plus runbook commits) — all of which are reflected in the current code under verification.

### Gaps Summary

No gaps. Phase 8 goal is achieved end-to-end:

1. Backend: OAuth flow, encrypted refresh-token persistence, daily APScheduler ping, normalized read-through events, single-boundary D-05 enforced, TokenScrubFilter active.
2. Frontend: 3-state Settings panel, shared reauth banner on Today + Settings, OAuth callback toast, 60s connection polling.
3. Deploy: Terraform secrets, load-env.sh wiring, runbook with smoke-test results, consent screen "In production" with screenshot evidence.
4. Tests: 41 backend GCal tests + 18 frontend GCal tests all green.
5. Real-world validation: Smoke test against `https://jarvis-assist.help` PASS in prod with three-signal token-death verification.

Multi-account is **out of scope** per the original phase CONTEXT (Phase 8 ships single-account-with-multi-calendar via D-07 fan-out within one Google account). Multi-account is captured as Phase 8.1 in `.planning/BACKLOG.md`.

The Paper MCP override is the only must-have not literally satisfied; it is intentionally accepted with documented rationale and Real-prod visual verification standing in for the missing artboards.

---

_Verified: 2026-05-22T14:25:00Z_
_Verifier: Claude (gsd-verifier)_
