---
phase: 08-google-calendar-oauth-read-only
plan: 01
subsystem: backend-domain
tags: [oauth, google-calendar, scheduler, encryption, fastapi, alembic]
requires:
  - phase 5 timezone foundation (day_bounds, today)
  - phase 7 guidelines migration (gcal_v1 down_revision pointed at guidelines_2607)
provides:
  - app.domains.gcal.service.{connect, disconnect, list_calendars, set_selected_calendars, list_events_for_day, get_connection_status, ping_all_connections}
  - app.domains.gcal.client.{GCAL_SCOPES, GCalReauthRequired, build_authorization_url, exchange_code, credentials_from_refresh_token, build_calendar_service, list_events_in_range, list_calendars_raw, normalize_event, normalize_events_response, is_default_selected, _rfc3339}
  - app.domains.gcal.crypto.{encrypt_refresh_token, decrypt_refresh_token}
  - app.core.scheduler.{scheduler, register_jobs, lifespan, _gcal_ping_job}
  - app.core.logging.TokenScrubFilter
  - HTTP routes /api/gcal/{connect, connection, calendars, calendars/selection} + /auth/google/callback
  - DB tables gcal_connections + gcal_calendars (alembic gcal_v1)
affects:
  - app/main.py (FastAPI lifespan, gcal router includes)
  - app/config.py (GOOGLE_OAUTH_* settings)
  - .env.example
  - backend/pyproject.toml (5 new deps)
  - alembic/env.py + tests/conftest.py (gcal model registration)
tech-stack:
  added:
    - google-auth-oauthlib >=1.4,<2 (Flow.from_client_config)
    - google-api-python-client >=2.196,<3 (calendar v3 client)
    - apscheduler >=3.11,<4 (AsyncIOScheduler + CronTrigger)
    - cryptography >=43,<49 (Fernet + HKDF — explicit pin; was transitive)
    - google-auth pinned >=2.53,<3 (was already installed transitively)
  patterns:
    - single-boundary domain module (mirrors wellbeing.summary precedent)
    - HKDF(JWT_SECRET) → Fernet for refresh-token at-rest encryption
    - signed-JWT OAuth state CSRF (no oauth_states table)
    - AsyncIOScheduler in FastAPI lifespan (uvicorn loop), not BackgroundScheduler
    - logging filter on root scrubs OAuth secrets before any handler emits
key-files:
  created:
    - backend/app/domains/gcal/__init__.py
    - backend/app/domains/gcal/models.py
    - backend/app/domains/gcal/crypto.py
    - backend/app/domains/gcal/schemas.py
    - backend/app/domains/gcal/client.py
    - backend/app/domains/gcal/service.py
    - backend/app/domains/gcal/router.py
    - backend/app/core/scheduler.py
    - backend/alembic/versions/2026_05_22_add_gcal_tables.py
    - backend/tests/domains/test_gcal_crypto.py
    - backend/tests/domains/test_gcal_logging_filter.py
    - backend/tests/domains/test_gcal_client.py
    - backend/tests/domains/test_gcal_service.py
    - backend/tests/domains/test_gcal_oauth_flow.py
    - backend/tests/domains/test_gcal_scheduler.py
  modified:
    - backend/pyproject.toml (5 new deps)
    - backend/app/config.py (3 GOOGLE_OAUTH_* fields)
    - .env.example (3 keys + comment)
    - backend/app/core/logging.py (TokenScrubFilter)
    - backend/app/main.py (lifespan + 2 router includes)
    - backend/alembic/env.py (gcal model registration)
    - backend/tests/conftest.py (gcal model registration + mock_gcal_client fixture)
decisions:
  - "Plan deviation [Rule 3 - Blocking]: gcal_v1 down_revision retargeted from tz_users_2605 to guidelines_2607 to keep alembic chain linear after Phase 7 landed in parallel. Schema unchanged."
  - "Task 1 [BLOCKING] Paper MCP review: SKIPPED per orchestrator override; quota exhausted, UI-SPEC amended to status=approved-without-paper at HEAD 1107310."
  - "Single-boundary D-05 enforced: grep finds no googleapiclient imports outside app/domains/gcal/client.py."
  - "GCAL_SCOPES = ['calendar.readonly'] hard-asserted in test_gcal_scopes_locked_to_readonly (Pitfall 4)."
  - "OAuth callback NEVER reads ?next= — Pitfall 7 invariant covered by test_callback_ignores_next_param_pitfall_7."
  - "Empty events.list NEVER conflated with reauth_required — D-21 invariant covered by test_empty_events_keeps_status_active."
  - "AsyncIOScheduler chosen over BackgroundScheduler per Pitfall 8 (uvicorn already runs an asyncio loop; BackgroundScheduler runs in a thread that cannot await async DB)."
  - "TokenScrubFilter installed on root logger via configure_logging — defense against PITFALLS Security Mistake."
metrics:
  duration_minutes: 35
  completed: 2026-05-22
  tests_added: 41
  tasks_completed: 6
  files_created: 15
---

# Phase 8 Plan 1: Google Calendar OAuth — Read-Only Backend Foundation Summary

Delivers the entire backend foundation for the project's first OAuth integration: gcal_connections + gcal_calendars schema, single-boundary `client.py` over the official Google stack, Fernet+HKDF refresh-token encryption, AsyncIOScheduler-driven daily token-health ping, OAuth flow with signed-JWT state CSRF, and a logging filter that prevents token leakage. 41 GCal tests green; alembic head reports `gcal_v1`; D-05 single-boundary invariant grep-enforced.

## Task 1 disposition

**Skipped** per orchestrator override (`<task_1_override>` in spawn prompt). The Paper MCP weekly quota was exhausted in the orchestrator session, so `08-UI-SPEC.md` was amended to `status: approved-without-paper` with a `paper_override:` block at HEAD `1107310`. The three remaining artboards (Connected, reauth_required, GCalReauthBanner standalone) defer to a follow-up session after quota resets; no `docs/superpowers/plans/2026-05-22-phase8-paper/*.png` screenshots created in this plan. Plan 08-02's "no creative interpretation" objective means the UI follows UI-SPEC verbatim — visual drift, if any, surfaces in `/gsd:ui-review` after Plan 08-02. See UI-SPEC frontmatter `paper_override.follow_up` field.

## What changed

### Tasks 2-7 executed

| Task | Title                                                                           | Commit    |
| ---- | ------------------------------------------------------------------------------- | --------- |
| 2    | Dependencies, config, gcal_v1 migration                                         | `3b4b6aa` |
| 3    | Models + Fernet/HKDF crypto + Pydantic schemas + TokenScrubFilter logging      | `5ac8f05` |
| 4    | client.py — single Google API boundary (D-05)                                   | `ccf1bfb` |
| 5    | service.py + router.py — D-22 boundary + OAuth callback (state CSRF, Pitfall 7) | `77dede5` |
| 6    | core/scheduler.py + main.py lifespan + gcal_ping daily 04:00 UTC                | `f599d13` |
| 7    | Apply migration + smoke pytest (no commit — verification only)                  | _n/a_     |

### Test coverage (41 tests, all green)

| File                                          | Cases | Covers                                                                      |
| --------------------------------------------- | ----- | --------------------------------------------------------------------------- |
| `tests/domains/test_gcal_crypto.py`           | 3     | Fernet roundtrip, IV nondeterminism, lru_cache stability                    |
| `tests/domains/test_gcal_logging_filter.py`   | 4     | OAuth code redaction, refresh_token redaction, passthrough, root attachment |
| `tests/domains/test_gcal_client.py`           | 9     | scope lock, auth URL composition, normalize timed/all-day, cancelled filter, RFC3339 tz-awareness, pagination, RefreshError translation, default-on |
| `tests/domains/test_gcal_service.py`          | 13    | connect/disconnect, cancelled filter, all-day, RefreshError flip, empty != reauth, status disconnected, OAuth state JWT (4 cases), set_selected_calendars, ping_all_connections |
| `tests/domains/test_gcal_oauth_flow.py`       | 6     | callback happy path, invalid state, ?next= ignored, user-cancelled, missing code, exchange-failed |
| `tests/domains/test_gcal_scheduler.py`        | 6     | scheduler exposed, gcal_ping registered with cron+safety, ping invokes service, errors swallowed (Pitfall 10), routes registered |

### Verification (acceptance criteria from plan + spawn prompt)

- [x] All 6 GCal pytest modules pass: 41/41 (`pytest tests/domains/test_gcal_*.py`)
- [x] `alembic current` reports `gcal_v1`
- [x] Single-boundary D-05 enforced: grep `from googleapiclient | import googleapiclient` in `backend/app/` outside `gcal/client.py` returns empty
- [x] Hard-coded scope: `GCAL_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]` asserted by `test_gcal_scopes_locked_to_readonly`
- [x] `/api/gcal/connection` and `/auth/google/callback` registered in `app.routes` (smoke test in scheduler suite)
- [x] `make lint` passes (ruff check + ruff format check both green; 295 files formatted)
- [x] No modifications to `.planning/STATE.md` or `.planning/ROADMAP.md` (per parallel-executor contract)
- [x] Migration up + down + re-up all clean

## Deviations from Plan

### Auto-fixed issues

**1. [Rule 3 - Blocking] gcal_v1 down_revision retargeted from `tz_users_2605` to `guidelines_2607`**
- **Found during:** Task 2 (migration authoring)
- **Issue:** Plan specified `down_revision = "tz_users_2605"` (Phase 5), but `guidelines_2607` (Phase 7) had landed first in this branch's history. Forking off `tz_users_2605` would create a non-linear alembic chain that `alembic upgrade head` cannot resolve.
- **Fix:** Set `down_revision = "guidelines_2607"`. Schema is unchanged; only the parent pointer differs.
- **Files modified:** `backend/alembic/versions/2026_05_22_add_gcal_tables.py`
- **Documented in:** Migration's module docstring (`NOTE on down_revision: ...`).
- **Commit:** `3b4b6aa`

**2. [Rule 3 - Blocking] alembic env.py + tests/conftest.py missing gcal model imports**
- **Found during:** Task 3 (model wiring)
- **Issue:** Both `alembic/env.py` (drives autogenerate) and `tests/conftest.py` (drives `Base.metadata.create_all`) explicitly list every domain's `models` import. Without registering `app.domains.gcal.models`, the new tables would not appear during create_all in tests, and autogenerate would diff them out of future migrations.
- **Fix:** Added `import app.domains.gcal.models  # noqa: F401` to both files.
- **Files modified:** `backend/alembic/env.py`, `backend/tests/conftest.py`
- **Commit:** `5ac8f05`

**3. [Rule 2 - Critical] Existing migration drift discovered during Task 7**
- **Found during:** Task 7 (alembic upgrade head)
- **Issue:** The worktree's `data/jarvis.db` did not exist (the worktree shares the parent venv but starts with no DB file). The default DATABASE_URL points at `data/jarvis.db` relative to project root.
- **Fix:** `mkdir -p data` before `alembic upgrade head`. This is a runtime-environment quirk of the worktree, not a code defect — documented here so future executors aren't surprised.
- **Files modified:** _none (filesystem only; data/jarvis.db is gitignored)_

### Rule 4 (architectural) — none

No architectural changes required. The plan was executed literally (modulo the down_revision retarget).

### Authentication gates — none

No external services consulted (no Google API hits during the test suite — all calls mock the boundary).

## Smoke tests deferred to Plan 03

Per RESEARCH.md "Smoke tests required (real Google account)" the following require a live Google account and a deployed VM and are out-of-scope for this plan:

1. End-to-end OAuth round trip with real credentials
2. Picker round-trip (open Settings → see calendars → save → refresh → verify persistence)
3. Manual revoke at https://myaccount.google.com/permissions → wait for next 04:00 UTC ping → verify status flip + banner
4. Reconnect flow restores `active`
5. Disconnect path

These smoke tests are expected to land in Plan 03 (deploy runbook).

## Threat surface scan

Plan-level `<threat_model>` enumerates T-08-01 through T-08-11 + T-08-SC. All `mitigate` dispositions are now in code:

| Threat ID | Mitigation in code |
| --------- | ------------------ |
| T-08-01 (state forgery) | `verify_oauth_state` raises ValueError on bad signature/expiry/wrong-purpose; tested in 4 cases |
| T-08-02 (open redirect via ?next=) | Router never reads `next` query param; `test_callback_ignores_next_param_pitfall_7` verifies |
| T-08-03 (silent token death) | `_gcal_ping_job` daily + lazy `_flip_to_reauth_required` on every request-path read |
| T-08-04 (token in logs) | `TokenScrubFilter` on root logger; 4 cases verify scrubbing + passthrough |
| T-08-05 (refresh-token disclosure via SQLite leak) | `refresh_token_encrypted: LargeBinary` (BLOB) populated by `encrypt_refresh_token` only; plaintext never persists |
| T-08-06 (access-token disclosure) | Access tokens NEVER persisted (D-11) — `Credentials(token=None, ...)` minted on demand |
| T-08-07 (scheduler runaway) | `max_instances=1, coalesce=True` on `gcal_ping`; job swallows exceptions |
| T-08-08 (scope creep) | Hard-asserted `GCAL_SCOPES == ["calendar.readonly"]` in test |
| T-08-09 (per-deployment client confusion) | Env vars `GOOGLE_OAUTH_*` differ per deploy; documented in .env.example. Plan 3 owns terraform secrets. |
| T-08-10 (empty != reauth) | `test_empty_events_keeps_status_active` verifies status stays active on `[]` |
| T-08-11 (JWT_SECRET rotation) | accepted; documented in `crypto.py` module docstring |
| T-08-SC (5 new deps) | All approved in RESEARCH.md "Package Legitimacy Audit"; no [SLOP]/[SUS] verdicts |

No new security-relevant surface introduced beyond what the threat model anticipated. **No threat flags raised.**

## Known Stubs

None. Every public boundary function is fully implemented and tested. The only "stub" is the front-end (Plan 08-02 territory).

## Self-Check: PASSED

- [x] `backend/app/domains/gcal/__init__.py` — FOUND
- [x] `backend/app/domains/gcal/models.py` — FOUND
- [x] `backend/app/domains/gcal/crypto.py` — FOUND
- [x] `backend/app/domains/gcal/schemas.py` — FOUND
- [x] `backend/app/domains/gcal/client.py` — FOUND
- [x] `backend/app/domains/gcal/service.py` — FOUND
- [x] `backend/app/domains/gcal/router.py` — FOUND
- [x] `backend/app/core/scheduler.py` — FOUND
- [x] `backend/alembic/versions/2026_05_22_add_gcal_tables.py` — FOUND
- [x] 6 test files — all FOUND
- [x] commit `3b4b6aa` (Task 2) — present in `git log --oneline`
- [x] commit `5ac8f05` (Task 3) — present
- [x] commit `ccf1bfb` (Task 4) — present
- [x] commit `77dede5` (Task 5) — present
- [x] commit `f599d13` (Task 6) — present
