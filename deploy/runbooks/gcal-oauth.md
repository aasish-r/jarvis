# Google Calendar OAuth — Operator Runbook

Audience: future Aasish at 2 AM. Concrete > comprehensive.

This runbook owns the operator-facing surface of Phase 8 (Google Calendar read-only). Code lives in `backend/app/domains/gcal/` (Plan 1) and `frontend/src/components/gcal/` (Plan 2). Infra lives in `deploy/terraform/secrets.tf` and `deploy/vm/load-env.sh` (Plan 3). This file documents what only a human can do: GCP Console clicks, deploy ordering, and 2 AM triage.

---

## Setup

Bootstrap order for a fresh deploy. **Order matters** (T-08-32 mitigation — see ## Deploy Ordering for failure modes).

1. **Create prod OAuth client in GCP Cloud Console.** Application type "Web application", redirect_uri **exactly** `https://jarvis-assist.help/auth/google/callback` (no trailing slash, no other variants). Per D-13, the prod client is distinct from the dev client (different redirect_uri). Record the last-4 of client_id below — never paste the full client_secret into chat / commits / PR descriptions (T-08-30).
2. **Enable the Google Calendar API on the project** (one-time, per project — surfaced during 2026-05-22 smoke):
   ```bash
   gcloud services enable calendar-json.googleapis.com --project=$GCP_PROJECT
   ```
   Without this, OAuth completes successfully and `gcal_connections` rows land healthy — but the FIRST `events.list` call returns `403 accessNotConfigured: Google Calendar API has not been used in project ... before or it is disabled`. Verify via `gcloud services list --enabled --project=$GCP_PROJECT | grep calendar-json`.
3. **Populate `deploy/terraform/terraform.tfvars`** (gitignored) with `google_oauth_client_id` and `google_oauth_client_secret`. The redirect_uri is hard-coded in `secrets.tf` as a string literal — not a tfvar — by design (Pitfall 6 mitigation).
4. **`make tf-apply`** — provisions three new Secret Manager secrets (`jarvis-google-oauth-client-id`, `jarvis-google-oauth-client-secret`, `jarvis-google-oauth-redirect-uri`) and grants `roles/secretmanager.secretAccessor` to the VM service account.
5. **Verify secrets exist:** `gcloud secrets list --filter="name~jarvis-google-oauth"` returns three rows, each with one ENABLED version.
6. **`make deploy`** — pushes new code (Plans 1+2). On container start, `deploy/vm/load-env.sh` reads the three secrets from Secret Manager and writes them into `/etc/jarvis/.env`. FastAPI picks them up via pydantic-settings.
7. **If `deploy/vm/load-env.sh` itself changed in the repo:** `make deploy` does NOT re-provision VM-level scripts. Run the one-time scp+install dance documented in ## Deploy Ordering before the new env vars actually reach the container.
8. **Move OAuth consent screen to "In production"** (D-15, Pitfall 1 mitigation). Without this step, refresh tokens issued in "Testing" mode silently die after 7 days. Screenshot evidence committed to `docs/runbook/2026-05-22-gcal-consent-published.png`.
9. **Run smoke tests** (## Smoke Test below) — local first against `make dev` with the dev OAuth client, then against `https://jarvis-assist.help` with a real Google account and the prod OAuth client.

### Dev environment setup

The dev OAuth client (last-4 `e0k8`) lives at `http://localhost:8000/auth/google/callback`. Critical dev-only env var that does NOT exist in prod:

| Env var | Dev value | Prod value | Why |
|---------|-----------|------------|-----|
| `FRONTEND_ORIGIN` | `http://localhost:5173` | (unset / empty) | Backend's post-callback `RedirectResponse(url="/settings?gcal=...")` is host-relative. In dev, uvicorn (`:8000`) and Vite (`:5173`) are different origins; without `FRONTEND_ORIGIN` set, the redirect lands on `:8000` → 404. In prod, Caddy fronts both origins on the same host so host-relative just works. |

Add `FRONTEND_ORIGIN=http://localhost:5173` to your local `.env` alongside the three `GOOGLE_OAUTH_*` keys. The OAuth callback is on the **backend** port (`:8000`), not the Vite port (`:5173`) — that detail is important when configuring the dev OAuth client's redirect_uri.

Also: `make db-migrate` before first `make dev` round-trip — the `gcal_v1` migration must be applied or `list_calendars` fails with `no such table: gcal_calendars`.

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
| `terraform apply` BUT skip Step 8 (consent screen "In production") | Setup appears successful — first user connects, refresh token works, planner reads work. **Day 8 silently fails** (Pitfall 1). The reauth banner saves the user but the trust hit is real. Fix: do Step 8 BEFORE first user connect. If already too late, run the SQL one-liner to clear pre-publish tokens (see ## Triage: Token Death) and have user reconnect after publishing. |
| Skip Caddy audit | `curl https://jarvis-assist.help/auth/google/callback` returns 404 from Caddy; OAuth callback never reaches FastAPI. Fix: re-check `deploy/vm/Caddyfile.tmpl` for unscoped `reverse_proxy 127.0.0.1:8000`, ship via `make caddy-deploy` (NOT `make deploy` — per memory `feedback_caddyfile_deploy_gotcha.md`, the standard deploy does not ship Caddyfile changes). |
| Skip Step 2 (enable Calendar API) | OAuth consent succeeds, `gcal_connections` row lands `status='active'`, but the very first `events.list` call returns `403 accessNotConfigured`. The reauth banner does NOT trigger because the failure is API-not-enabled, not `invalid_grant`. User sees "Connected" in Settings but no events anywhere. Fix: `gcloud services enable calendar-json.googleapis.com --project=$GCP_PROJECT`; no redeploy needed — the next read succeeds immediately. |
| Edit `deploy/vm/load-env.sh` but skip the manual scp | Container restarts but `/etc/jarvis/.env` keeps the old shape — cloud-init's `write_files` only ran at first boot (memory `feedback_cloudinit_first_boot_only.md`). `make deploy` rebuilds the image but does NOT re-provision VM-level files. Symptom: secret exists in Secret Manager, terraform `Apply complete!`, but the new env var is not in `/etc/jarvis/.env` and the container 500s on first OAuth use. Fix below. |

### Re-provisioning `/opt/jarvis/load-env.sh`

Production runs on Azure, where `/etc/jarvis/.env` is rendered from Secret Manager by `make azure-env-push` (then `make azure-restart`); `deploy/azure/vm/load-env.sh` only validates. The procedure below applies to the GCP VM (staging, and the GCP rollback unit). When `deploy/vm/load-env.sh` changes in the repo, run this manually after the next `make deploy`:

```bash
VM_NAME=$(cd deploy/terraform && terraform output -raw vm_name)
VM_ZONE=$(cd deploy/terraform && terraform output -raw vm_zone)

gcloud compute scp deploy/vm/load-env.sh \
  "${VM_NAME}:/tmp/load-env.sh.new" \
  --zone="${VM_ZONE}" --tunnel-through-iap

deploy/scripts/staging-ssh.sh --command='\
  sudo install -m 0755 /tmp/load-env.sh.new /opt/jarvis/load-env.sh && \
  rm /tmp/load-env.sh.new'
```

Confirm with `make ssh && sudo grep -E "^GOOGLE_OAUTH" /etc/jarvis/.env | sed "s/=.*/=<set>/"` — three lines, each `=<set>`.

This procedure also applies to `deploy/vm/Caddyfile.tmpl` (use `make caddy-deploy` instead) and any other file under `deploy/vm/`. Treat that directory as "VM-side code that does NOT auto-deploy."

### Why secrets-missing does not crash on boot

Plan 1 Task 2 chose to default the three `GOOGLE_OAUTH_*` fields to empty strings in `backend/app/config.py` rather than raising via pydantic-settings. **Rationale:** the feature is opt-in. Crashing the entire backend because one optional integration is unconfigured would block `/api/health`, `/api/tasks`, and every other domain.

The trade-off: missing-secret failures surface only when a user clicks **Connect**, not at deploy time. This matches Jarvis's "fail loud where the user is" posture for nutrition (memory `feedback_fail_loud_not_silent.md`) — the failure mode is bounded to the relevant domain (Pitfall 5 — logging informs why we want the fail-loud signal at OAuth-flow time, not startup-time).

Operationally: after `make deploy`, run `make ssh && docker exec jarvis-jarvis-1 python -c "from app.config import settings; print('OAUTH OK' if settings.google_oauth_client_id else 'OAUTH MISSING')"` as a one-liner sanity check. The runbook embeds this exact one-liner in the ## Operator Daily Checks section as item #5.

---

## Operator Daily Checks

Quick observability list. Items 1–3 are daily, item 4 is **quarterly** (T-08-33 mitigation), item 5 is post-deploy.

1. **Health:** `curl -s $(make url)/api/health` returns 200.
2. **Active connections:** `make ssh` then `docker exec jarvis-jarvis-1 sqlite3 /mnt/data/jarvis.db "SELECT user_id, status, last_pinged_at FROM gcal_connections"` — healthy state shows one row per user with `status='active'` and `last_pinged_at` within last 25h.
3. **Daily ping job alive:** `make logs | grep gcal_ping | tail -5` — shows scheduled invocations at 04:00 UTC daily.
4. **Quarterly: confirm consent screen still says "In production"** at `https://console.cloud.google.com/auth/audience` (Google moved this from the old `/apis/credentials/consent` path into the new "Google Auth Platform → Audience" page). On that page, "Back to testing" is a literal button — **never click it without an explicit reauth-everyone plan**, because clicking it silently re-introduces the 7-day refresh-token expiry trap (Pitfall 1) for every token issued afterward. T-08-33 mitigation.
5. **OAuth secrets loaded:** `make ssh && docker exec jarvis-jarvis-1 python -c "from app.config import settings; print('OAUTH OK' if settings.google_oauth_client_id else 'OAUTH MISSING')"` returns `OAUTH OK`. Run this after every `make deploy` and after any `deploy/vm/load-env.sh` re-provision (see ## Deploy Ordering).

---

## Triage: Token Death

User reports "Jarvis stopped seeing my meetings." Four-step diagnosis. **Container is `jarvis-jarvis-1`** (compose-prefixed), NOT `jarvis`:

1. **Check status:** `make ssh && docker exec jarvis-jarvis-1 sqlite3 /mnt/data/jarvis.db "SELECT status, last_pinged_at, last_error FROM gcal_connections WHERE user_id=?"`
   - If `status='reauth_required'`: user just needs to click **Reconnect**. The banner from Plan 2 should be visible on Today; if not, Plan 2 has a bug — see step 4 below.
2. **If `status='active'` but `last_pinged_at` is >24h ago:** the cron is dead. Check `make logs | grep -E 'gcal_ping|scheduler'` — restart the container with `make ssh && docker restart jarvis-jarvis-1`.
3. **Force a manual ping** (skip waiting until 04:00 UTC):
   ```bash
   make ssh && docker exec jarvis-jarvis-1 python -c "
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
make ssh && docker exec jarvis-jarvis-1 sqlite3 /mnt/data/jarvis.db \
  'DELETE FROM gcal_calendars; DELETE FROM gcal_connections;'
```

User clicks **Connect** again on `/settings`; new refresh token is issued in "In production" mode with indefinite lifetime.

---

## Smoke Test

Six-step real-Google-account verification (verbatim from RESEARCH.md §"Smoke tests required"). Append a new `## Smoke Test Run YYYY-MM-DD` sub-section each time it is re-executed.

### Local first (mandatory)

The 2026-05-22 prod smoke caught **five** real bugs against `make dev` BEFORE prod ever saw them. Skipping local smoke would have shipped prod broken five times in a row. Always run the local round-trip first:

1. **Local Connect:** `make dev`, browse to `http://localhost:5173/settings`, click **Connect Google Calendar**, complete consent with the dev Google account. Verify the redirect lands at `http://localhost:5173/settings?gcal=connected` (NOT `:8000/settings?gcal=connected` — if it does, `FRONTEND_ORIGIN` is missing from `.env`). DB check: `sqlite3 /Users/arampalli/code/misc/jarvis/data/jarvis.db "SELECT user_id, email, status FROM gcal_connections"`.
2. **Local Picker:** verify all calendars appear with names + colors; primary + owner-role pre-checked.
3. **Local Save:** toggle one off, click Save, hard-refresh. Verify persistence via the same `sqlite3` command.
4. **Local Token death:** revoke at `https://myaccount.google.com/permissions`, then run the manual-ping one-liner against the **dev** Python env: `cd backend && ./venv/bin/python -c "import asyncio; from app.core.db import async_session; from app.domains.gcal.service import ping_all_connections; ..."`. Verify `status='reauth_required'` and the banner renders on Today.
5. **Local Reconnect:** click **Reconnect**, complete OAuth again, verify `status='active'`.
6. **Local Disconnect:** verify both `gcal_connections` and `gcal_calendars` rows gone for the user; banner gone.

Dev OAuth client redirect_uri MUST be `http://localhost:8000/auth/google/callback` (backend port — NOT 5173, where Vite serves the SPA). Vite proxies `/api/*` to `:8000`, but the OAuth callback hits the backend directly via Google's redirect; the dev client must be configured for the backend port.

### Prod

- [ ] **1. Connect a real Google account** from prod. Verify `gcal_connections` row appears, refresh token decrypts.
- [ ] **2. Open the calendar picker** — verify all the user's calendars appear with correct names and colors.
- [ ] **3. Save a selection** (some on, some off). Refresh. Verify selection persists.
- [ ] **4. Manually revoke** the app at `https://myaccount.google.com/permissions`. Trigger a manual ping per the one-liner in ## Triage: Token Death step 3 (container is `jarvis-jarvis-1`). Verify `status` flips to `reauth_required` and banner appears on Today.
- [ ] **5. Click Reconnect.** Verify a fresh OAuth flow restores `active` status.
- [ ] **6. Disconnect.** Verify row gone, banner gone, `events.list` returns empty without error.

---

## Smoke Test Run 2026-05-22

**Operator:** Aasish. **Local first:** `make dev` round-trip (dev client `e0k8`). **Then:** `https://jarvis-assist.help` round-trip (prod client `cld4`).

| Step | Local result | Prod result |
|------|--------------|-------------|
| 1. Connect | ✓ `aasishrampalli1997@gmail.com`, `status=active`, `last_refreshed_at` populated. Toast appeared. | ✓ Same — verified via `gcal_connections` row on the VM. |
| 2. Picker | ✓ 5 calendars rendered with names + color swatches; 3 pre-selected (primary + owner-role per D-16). | ✓ — same accounts surface the same calendars in prod. |
| 3. Save | ✓ Toggle "Family" off, click Save, reload — persisted. | ✓ |
| 4. Token death | ✓ Three independent signals: DB `status=reauth_required`, Today-page banner above date, Settings-page inline banner + opacity-60 list. | ✓ |
| 5. Reconnect | ✓ Fresh `last_refreshed_at`, `status=active`, banner gone. | ✓ |
| 6. Disconnect | ✓ Both `gcal_connections` and `gcal_calendars` empty; undo toast appeared; panel returned to disconnected. | ✓ |

**Fixes shipped during this smoke (3 commits on top of Phase 8):**
- `e46c34c` — `/api/gcal/connect` returns `{auth_url}` JSON instead of 302; frontend fetches via authenticated axios then navigates. (`window.location.href` doesn't carry JWT bearer.)
- `01792a1` — `Flow.from_client_config(autogenerate_code_verifier=False)` — `google_auth_oauthlib` 1.2+ enables PKCE by default, but our two-Flow architecture loses the verifier across the redirect. CSRF is handled by signed-JWT state instead.
- `9fc5141` — `FRONTEND_ORIGIN` setting added; dev `.env` sets `http://localhost:5173`, prod uses empty default (host-relative redirect, which works because Caddy fronts both origins).

**Two additional findings:**
- GCP Calendar API needed manual enable (`gcloud services enable calendar-json.googleapis.com`).
- `/opt/jarvis/load-env.sh` did NOT auto-update with `make deploy` — required manual scp+install+restart per ## Deploy Ordering. Memory `feedback_cloudinit_first_boot_only.md` is the canonical reference.

**Multi-account out of scope:** Phase 8 ships single-account-with-multi-calendar (D-07 fan-out within one Google account). Multi-account (e.g., personal + work) deferred to Phase 8.1 — see `.planning/BACKLOG.md`.

---

## Pitfall 1 Watch

> **Refresh tokens issued in "Testing" mode expire after 7 days.** ANY publishing-status drift back to "Testing" silently re-introduces the trap. The Operator Daily Checks #4 quarterly review is mandatory; do not skip. The "Back to testing" button on `https://console.cloud.google.com/auth/audience` is one click away — treat it as if it were `rm -rf /`.

## Pitfall 4 Watch (PKCE)

> **`google_auth_oauthlib` 1.2+ enables PKCE by default.** Our two-Flow architecture (`build_authorization_url` and `exchange_code` are separate request spans, each constructing a fresh `Flow`) loses the auto-generated `code_verifier` across the redirect. The library then errors at token exchange with `InvalidGrantError: Missing code verifier`. `backend/app/domains/gcal/client.py` MUST keep `autogenerate_code_verifier=False` on `Flow.from_client_config(...)`. CSRF defense is provided by the signed-JWT state (`make_oauth_state` / `verify_oauth_state`) — PKCE is redundant for our threat model.

## OAuth-init pattern

> **`/api/gcal/connect` returns JSON, not a 302.** A naive implementation would `RedirectResponse` directly to Google. But the frontend triggers Connect via `window.location.href = "/api/gcal/connect"`, which does NOT carry the `Authorization: Bearer <jwt>` header — the route's `Depends(get_current_user)` then returns 401 to anonymous browser navigation. The route returns `{auth_url: string}` JSON; the frontend fetches it via authenticated axios, then issues `window.location.href = auth_url`. Any future Google-tier integration that adds an OAuth-init route must follow the same JSON+navigate pattern.
