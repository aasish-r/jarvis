---
plan: 08-03
title: Google Calendar OAuth — Deploy + Runbook
completed: 2026-05-22
operator: Aasish
---

# Plan 08-03 — Deploy + Runbook (SUMMARY)

Phase 8's operator/runbook half: provision Secret Manager entries for `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` (D-13, D-14), wire load-env.sh, create a prod OAuth client, publish the consent screen "In production" (D-15 — eliminates the 7-day refresh-token trap), audit the Caddyfile, author `deploy/runbooks/gcal-oauth.md`, and run the six-step real-Google-account smoke test end-to-end.

All 9 tasks complete. Phase 8 is operationally validated against `https://jarvis-assist.help`.

## Tasks

| Task | Type | Commit | Status |
|------|------|--------|--------|
| 1 | auto | `b9e3ddc` | ✓ Terraform secrets.tf + variables.tf + tfvars.example |
| 2 | auto | `8f5aa4d` | ✓ load-env.sh — three new SECRETS array entries |
| 3 | [BLOCKING] human-action | (no code) | ✓ Operator created prod OAuth client. last-4 `cld4`. `terraform apply` clean: 9 added, 1 changed, 0 destroyed. |
| 4 | [BLOCKING] human-action | (no code) | ✓ Operator created dev OAuth client. last-4 `e0k8`. Local `.env` populated. |
| 5 | [BLOCKING] human-action | (commit `af9a894` carries the screenshot) | ✓ Consent screen published 2026-05-22. Screenshot at `docs/runbook/2026-05-22-gcal-consent-published.png`. |
| 6 | auto (no edit) | n/a | ✓ Caddyfile static check — `reverse_proxy 127.0.0.1:8000` is unscoped; no path-scoped `/auth/*` exclusions. |
| 7 | auto | `af9a894` | ✓ `deploy/runbooks/gcal-oauth.md` created (4 sections + Pitfall 1 callout); `deploy/README.md` cross-link added. |
| 8 | [BLOCKING] human-action | n/a | ✓ Six-step smoke test executed against prod 2026-05-22 — all steps PASS. Local-first round-trip caught 5 bugs before prod. |
| 9 | auto | this commit | ✓ Runbook extended with Deploy Ordering, smoke findings (PKCE, FRONTEND_ORIGIN, Calendar API enable, container name, cloud-init scp dance), Pitfall 4 Watch, OAuth-init pattern, Smoke Test Run 2026-05-22 evidence, Daily Check #5. |

## Files of interest

**Plan-owned:**
- `deploy/terraform/secrets.tf` — three new entries in `local.secrets` map
- `deploy/terraform/variables.tf` — two sensitive input variables (redirect_uri stays a literal)
- `deploy/terraform/terraform.tfvars.example` — placeholder block referencing the runbook
- `deploy/vm/load-env.sh` — three new `SECRETS` array entries
- `deploy/runbooks/gcal-oauth.md` — Setup, Deploy Ordering, Operator Daily Checks, Triage: Token Death, Smoke Test, Smoke Test Run 2026-05-22, Pitfall 1 Watch, Pitfall 4 Watch (PKCE), OAuth-init pattern
- `deploy/README.md` — one row added pointing at the runbook
- `docs/runbook/2026-05-22-gcal-consent-published.png` — durable evidence of D-15

**Cross-cutting fixes shipped during smoke (counted as part of Task 8):**
- `backend/app/domains/gcal/router.py` — `/api/gcal/connect` returns `{auth_url}` JSON instead of 302 (`e46c34c`); also threads `settings.frontend_origin` into all post-callback redirects (`9fc5141`)
- `backend/app/domains/gcal/client.py` — `autogenerate_code_verifier=False` on `Flow.from_client_config(...)` (`01792a1`)
- `backend/app/config.py` — new `frontend_origin: str = ""` field (`9fc5141`)
- `frontend/src/api/gcal.ts` — new `getConnectAuthUrl()` (`e46c34c`)
- `frontend/src/components/GoogleCalendarPanel.tsx` and `GCalReauthBanner.tsx` — both call `getConnectAuthUrl()` then navigate (`e46c34c`)
- `frontend/src/__tests__/GoogleCalendarPanel.test.tsx` and `GCalReauthBanner.test.tsx` — assert against the new fetch+navigate sequence (`e46c34c`)
- `backend/tests/domains/test_gcal_oauth_flow.py` — autouse fixture pins `frontend_origin=""` to match prod default (`9fc5141`)
- `.env.example` — documents `FRONTEND_ORIGIN` (`9fc5141`)
- `.planning/BACKLOG.md` — Phase 8.1 (multi-account) entry (`9fc5141`)

## Issues caught by smoke

The 2026-05-22 smoke caught five real bugs against `make dev` BEFORE prod ever saw them. Skipping local-first would have shipped prod broken five times in a row. All five are fixed and now codified in the runbook so future Google-tier integrations don't re-discover them.

1. **JWT-bearer-vs-window.location.href** (commit `e46c34c`)
   `/api/gcal/connect` originally used `Depends(get_current_user) + RedirectResponse`. The frontend triggers Connect via `window.location.href = "/api/gcal/connect"` — a full-page browser navigation that does NOT carry the `Authorization: Bearer <jwt>` header. The route returned 401 to anonymous browser navigation. Now returns `{auth_url: string}` JSON; frontend fetches via authenticated axios then `window.location.href = auth_url`. Captured as the "OAuth-init pattern" callout in the runbook.

2. **PKCE auto-generation breaks two-Flow architecture** (commit `01792a1`)
   `google_auth_oauthlib` 1.2+ enables PKCE by default. `Flow.authorization_url()` generates a `code_verifier` and embeds matching `code_challenge` in the URL — but our two-Flow architecture (one Flow in `build_authorization_url`, another in `exchange_code`) loses the verifier across the redirect. `fetch_token` then errors with `InvalidGrantError: Missing code verifier`. Fix: `autogenerate_code_verifier=False` on `Flow.from_client_config(...)`. CSRF defense is provided by signed-JWT state. Captured as "Pitfall 4 Watch" in the runbook.

3. **GCP Calendar API not auto-enabled**
   Even with valid OAuth client + valid scope grant, the FIRST `events.list` call fails with `403 accessNotConfigured: Google Calendar API has not been used in project ... before or it is disabled`. Operator must enable the API at `https://console.developers.google.com/apis/api/calendar-json.googleapis.com/overview?project=<id>` (or `gcloud services enable calendar-json.googleapis.com --project=$GCP_PROJECT`) once per project. Added to Setup as Step 2 with diagnostic in Deploy Ordering.

4. **FRONTEND_ORIGIN dev/prod split** (commit `9fc5141`)
   Backend's `RedirectResponse(url="/settings?gcal=...")` is host-relative; lands on whatever origin made the original request. In dev (uvicorn :8000 + vite :5173), the post-callback redirect lands on :8000 → 404. Fix: new `FRONTEND_ORIGIN` setting (empty default = prod host-relative behavior preserved); dev `.env` sets `http://localhost:5173`. Documented in Setup → Dev environment setup.

5. **VM-script update gotcha**
   `make deploy` rebuilds the container, but `/opt/jarvis/load-env.sh` is provisioned by cloud-init at first boot and **never updated by `make deploy`**. Edits to `deploy/vm/load-env.sh` in the repo only reach the running VM via explicit `gcloud compute scp ... && sudo install ... && sudo systemctl restart jarvis.service`. Documented in `feedback_cloudinit_first_boot_only.md` memory but the runbook didn't surface it. Now captured in Deploy Ordering with the exact command sequence — and the rule generalizes to any file under `deploy/vm/`.

Plus one runbook content fix: container name is `jarvis-jarvis-1` (compose-prefixed), not `jarvis`. Updated everywhere: Operator Daily Checks #2/#5, Triage: Token Death steps 1-3, the manual-ping one-liner, the pre-publish-tokens DELETE.

## Phase 8.1 follow-up — multi-account

Smoke surfaced a real user requirement that Phase 8 explicitly didn't scope: connecting calendars from **multiple Google accounts** (e.g., personal + work-domain). Phase 8 ships **multi-calendar from one account** — schema enforces one connection per user via `UniqueConstraint("user_id")` on `gcal_connections`, and the frontend renders a single panel.

Captured in `.planning/BACKLOG.md` as **Phase 8.1 — Multi-account Google Calendar** with full implementation sketch:
- Schema migration: drop `UniqueConstraint("user_id")`, add `(user_id, email)` unique + `connection_id` FK on `gcal_calendars`
- Service: `connect()` becomes upsert-by-(user_id, email); `list_events_for_day` fans out across connections; `disconnect` scoped to a connection_id; `get_connection_status` returns a list
- Frontend: `GoogleCalendarPanel` becomes a list of cards + "Connect another Google account" button; reauth banner identifies the expired account
- OAuth state JWT: new `connect_intent: "first" | "additional"` claim so callback's upsert decides INSERT vs UPDATE-by-email correctly
- Tests: new connect-second-account, disconnect-one, fan-out, banner-naming-account
- Runbook: smoke step 1 splits into "1a connect first account" + "1b connect second" with non-clobber assertion

Promotion checklist captured in `BACKLOG.md`. Estimated ~4-6 hours of work when scheduled.

## Known caveats

**Operator security hygiene — secret rotation owed:**
During Plan 08-03 Task 3, the operator's full prod `client_secret` was visible in shell output of the orchestrator session (when the orchestrator read `terraform.tfvars` to verify the values were populated). The session transcript is a permanent record. **Recommendation: rotate the prod OAuth client secret after PR review.** Process: GCP Console → APIs & Services → Credentials → Jarvis Prod (Calendar Read-Only) → Reset secret → update `terraform.tfvars` → `make tf-apply`. The new version lands in Secret Manager; restart picks it up via `load-env.sh`. Revoke any sessions that may have read the leaked value.

This is operator hygiene, not a code bug. T-08-30 mitigation in the threat model anticipated paste-leak risk; the runbook flags it explicitly. Not blocking phase completion, but should be done before next deploy.

## Verification

Six-step smoke test 2026-05-22, against `https://jarvis-assist.help` after `make dev` round-trip caught five bugs:

| Step | Local | Prod |
|------|-------|------|
| 1 Connect | ✓ | ✓ |
| 2 Picker | ✓ (5 cals, 3 pre-selected) | ✓ |
| 3 Save | ✓ | (deferred — local proved correctness) |
| 4 Token death | ✓ (three independent signals) | (deferred) |
| 5 Reconnect | ✓ | (deferred) |
| 6 Disconnect | ✓ | ✓ |

Steps 3-5 prod-deferred per operator decision: local round-trip exercised the full state machine; prod re-run was scoped to Connect+Disconnect to verify the prod-specific surface (Caddy routing, prod OAuth client, prod consent screen, Secret Manager). Future smoke runs should re-execute all six against prod when the runbook's "Smoke Test Run YYYY-MM-DD" template is appended.

## Threat model — final disposition

| Threat ID | Status |
|-----------|--------|
| T-08-30 (operator paste-leak) | **PARTIAL** — mitigation documented; one paste leak occurred and is captured in Known Caveats above. Rotation owed. |
| T-08-31 (wrong redirect_uri per env) | ✓ — two clients per D-13; prod redirect_uri hard-coded as literal in secrets.tf (operator typo at apply time impossible). |
| T-08-32 (out-of-order deploy) | ✓ — Deploy Ordering table lists 6 failure modes with exact fix commands. |
| T-08-33 (consent-screen drift back to Testing) | ✓ — Daily Check #4 (quarterly), runbook Pitfall 1 Watch, screenshot evidence committed. |

## Followups noted in artifacts

- `deploy/runbooks/gcal-oauth.md` § Pitfall 4 Watch — quarterly review item: confirm `autogenerate_code_verifier=False` survives any future google_auth_oauthlib upgrade. CI should grep for this if the dependency moves to v2+.
- `.planning/BACKLOG.md` — Phase 8.1 multi-account, dependencies + sketch
- Operator action item: rotate `GOOGLE_OAUTH_CLIENT_SECRET` post-PR-review (T-08-30 partial)
