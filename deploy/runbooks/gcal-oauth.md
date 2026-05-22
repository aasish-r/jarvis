# Google Calendar OAuth — Operator Runbook

Audience: future Aasish at 2 AM. Concrete > comprehensive.

This runbook owns the operator-facing surface of Phase 8 (Google Calendar read-only). Code lives in `backend/app/domains/gcal/` (Plan 1) and `frontend/src/components/gcal/` (Plan 2). Infra lives in `deploy/terraform/secrets.tf` and `deploy/vm/load-env.sh` (Plan 3). This file documents what only a human can do: GCP Console clicks, deploy ordering, and 2 AM triage.

---

## Setup

Bootstrap order for a fresh deploy. **Order matters** (T-08-32 mitigation — see ## Deploy Ordering for failure modes).

1. **Create prod OAuth client in GCP Cloud Console.** Application type "Web application", redirect_uri **exactly** `https://jarvis-assist.help/auth/google/callback` (no trailing slash, no other variants). Per D-13, the prod client is distinct from the dev client (different redirect_uri). Record the last-4 of client_id below — never paste the full client_secret into chat / commits / PR descriptions (T-08-30).
2. **Populate `deploy/terraform/terraform.tfvars`** (gitignored) with `google_oauth_client_id` and `google_oauth_client_secret`. The redirect_uri is hard-coded in `secrets.tf` as a string literal — not a tfvar — by design (Pitfall 6 mitigation).
3. **`make tf-apply`** — provisions three new Secret Manager secrets (`jarvis-google-oauth-client-id`, `jarvis-google-oauth-client-secret`, `jarvis-google-oauth-redirect-uri`) and grants `roles/secretmanager.secretAccessor` to the VM service account.
4. **Verify secrets exist:** `gcloud secrets list --filter="name~jarvis-google-oauth"` returns three rows, each with one ENABLED version.
5. **`make deploy`** — pushes new code (Plans 1+2). On container start, `deploy/vm/load-env.sh` reads the three secrets from Secret Manager and writes them into `/etc/jarvis/.env`. FastAPI picks them up via pydantic-settings.
6. **Move OAuth consent screen to "In production"** (D-15, Pitfall 1 mitigation). Without this step, refresh tokens issued in "Testing" mode silently die after 7 days. Screenshot evidence committed to `docs/runbook/2026-05-22-gcal-consent-published.png`.
7. **Run smoke tests** (## Smoke Test below) against `https://jarvis-assist.help` with a real Google account.

### Recorded client_ids

| Environment | client_id last-4 | redirect_uri |
|-------------|------------------|--------------|
| **PROD**    | `cld4`           | `https://jarvis-assist.help/auth/google/callback` |
| **DEV** — never use in prod | `e0k8`           | `http://localhost:8000/auth/google/callback` |

**Consent screen publish date:** 2026-05-22 by Aasish. Verification submission deferred per D-15 (see Deferred Ideas in `08-CONTEXT.md`). Evidence: `docs/runbook/2026-05-22-gcal-consent-published.png`.

---

## Deploy Ordering

The Setup steps must run in this order. Running them out of order produces these failure modes:

| If you do this | What breaks |
|----------------|-------------|
| `terraform apply` WITHOUT populating `google_oauth_client_id` in tfvars | Terraform errors on the `secret_version` resource: `"data" is required` because the var has no default. Fix: populate tfvars and re-apply. |
| `make deploy` BEFORE `terraform apply` | Container starts (config.py defaults are `""`), but the first OAuth Connect click fails at runtime with `google.auth.exceptions.MalformedError: client_id is required`. NO 5xx from `/api/health` — only the OAuth flow path fails. Fix: `terraform apply`, then re-deploy or wait ~30s for next health-check restart. |
| `terraform apply` BUT skip Task 5 (consent screen "In production") | Setup appears successful — first user connects, refresh token works, planner reads work. **Day 8 silently fails** (Pitfall 1). The reauth banner saves the user but the trust hit is real. Fix: do Task 5 BEFORE first user connect. If already too late, run the SQL one-liner to clear pre-publish tokens (see ## Triage: Token Death) and have user reconnect after publishing. |
| Skip Caddy audit (Task 6) | `curl https://jarvis-assist.help/auth/google/callback` returns 404 from Caddy; OAuth callback never reaches FastAPI. Fix: re-check `deploy/vm/Caddyfile.tmpl` for unscoped `reverse_proxy 127.0.0.1:8000`, ship via `make caddy-deploy` (NOT `make deploy` — per memory `feedback_caddyfile_deploy_gotcha.md`, the standard deploy does not ship Caddyfile changes). |

### Why secrets-missing does not crash on boot

Plan 1 chose to default the three `GOOGLE_OAUTH_*` fields to empty strings in `backend/app/config.py` rather than raising via pydantic-settings. **Rationale:** the feature is opt-in. Crashing the entire backend because one optional integration is unconfigured would block `/api/health`, `/api/tasks`, and every other domain.

The trade-off: missing-secret failures surface only when a user clicks **Connect**, not at deploy time. This matches Jarvis's "fail loud where the user is" posture for nutrition (memory `feedback_fail_loud_not_silent.md`) — the failure mode is bounded to the relevant domain.

Operationally: after `make deploy`, run the OAuth-loaded check from ## Operator Daily Checks item #5 to confirm the three env vars reached the FastAPI process.

---

## Operator Daily Checks

Quick observability list. Items 1–3 are daily, item 4 is **quarterly** (T-08-33 mitigation), item 5 is post-deploy.

1. **Health:** `curl -s $(make url)/api/health` returns 200.
2. **Active connections:** `make ssh` then `docker exec jarvis sqlite3 /mnt/data/jarvis.db "SELECT user_id, status, last_pinged_at FROM gcal_connections"` — healthy state shows one row per user with `status='active'` and `last_pinged_at` within last 25h.
3. **Daily ping job alive:** `make logs | grep gcal_ping | tail -5` — shows scheduled invocations at 04:00 UTC daily.
4. **Quarterly: confirm consent screen still says "In production"** at `https://console.cloud.google.com/auth/audience` (Google moved this from the old `/apis/credentials/consent` path into the new "Google Auth Platform → Audience" page). On that page, "Back to testing" is a literal button — **never click it without an explicit reauth-everyone plan**, because clicking it silently re-introduces the 7-day refresh-token expiry trap (Pitfall 1) for every token issued afterward. T-08-33 mitigation.
5. **OAuth secrets loaded:** `make ssh && docker exec jarvis python -c "from app.config import settings; print('OAUTH OK' if settings.google_oauth_client_id else 'OAUTH MISSING')"` returns `OAUTH OK`.

---

## Triage: Token Death

User reports "Jarvis stopped seeing my meetings." Four-step diagnosis:

1. **Check status:** `make ssh && docker exec jarvis sqlite3 /mnt/data/jarvis.db "SELECT status, last_pinged_at, last_error FROM gcal_connections WHERE user_id=?"`
   - If `status='reauth_required'`: user just needs to click **Reconnect**. The banner from Plan 2 should be visible on Today; if not, Plan 2 has a bug — see step 4 below.
2. **If `status='active'` but `last_pinged_at` is >24h ago:** the cron is dead. Check `make logs | grep -E 'gcal_ping|scheduler'` — restart the container with `make ssh && docker restart jarvis`.
3. **Force a manual ping** (skip waiting until 04:00 UTC):
   ```bash
   make ssh && docker exec jarvis python -c "
   import asyncio
   from app.core.db import async_session
   from app.domains.gcal.service import ping_all_connections
   async def go():
       async with async_session() as db:
           await ping_all_connections(db)
           await db.commit()
   asyncio.run(go())
   "
   ```
   Outputs nothing on success; raises `GCalReauthRequired` internally if the token died, which is caught and flips `status` to `reauth_required`.
4. **If banner is missing despite `status='reauth_required'`:** verify React Query cache hasn't been cleared by browser DevTools; force a re-fetch via window focus or `queryClient.invalidateQueries({queryKey: ['gcal']})` in DevTools. Per D-21, an empty events list does NOT trigger the banner — only the `status` field does (Pitfall 2 mitigation).

### Clearing pre-publish tokens

If the consent screen was "Testing" when a user first connected, their refresh token is on a 7-day timer. After moving to "In production", you SHOULD wipe and force-reconnect. Single-user app today, so at most one row per table:

```bash
make ssh && docker exec jarvis sqlite3 /mnt/data/jarvis.db \
  'DELETE FROM gcal_calendars; DELETE FROM gcal_connections;'
```

User clicks **Connect** again on `/settings`; new refresh token is issued in "In production" mode with indefinite lifetime.

---

## Smoke Test

Six-step real-Google-account verification (verbatim from RESEARCH.md §"Smoke tests required"). Append a new `## Smoke Test Run YYYY-MM-DD` sub-section each time it is re-executed.

- [ ] **1. Connect a real Google account** from local dev or prod. Verify `gcal_connections` row appears, refresh token decrypts.
- [ ] **2. Open the calendar picker** — verify all the user's calendars appear with correct names and colors.
- [ ] **3. Save a selection** (some on, some off). Refresh. Verify selection persists.
- [ ] **4. Manually revoke** the app at `https://myaccount.google.com/permissions`. Trigger a manual ping per the one-liner in ## Triage: Token Death step 3. Verify `status` flips to `reauth_required` and banner appears on Today.
- [ ] **5. Click Reconnect.** Verify a fresh OAuth flow restores `active` status.
- [ ] **6. Disconnect.** Verify row gone, banner gone, `events.list` returns empty without error.

---

## Pitfall 1 Watch

> **Refresh tokens issued in "Testing" mode expire after 7 days.** ANY publishing-status drift back to "Testing" silently re-introduces the trap. The Operator Daily Checks #4 quarterly review is mandatory; do not skip. The "Back to testing" button on `https://console.cloud.google.com/auth/audience` is one click away — treat it as if it were `rm -rf /`.
