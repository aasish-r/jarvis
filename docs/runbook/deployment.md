# Jarvis Deployment — Design Spec

**Date:** 2026-05-06
**Status:** Approved for implementation
**Audience:** Solo operator (one user, personal life-coaching app)

## Goal

Ship Jarvis to a production URL that the owner can reach from any device, at the lowest possible recurring cost, with the smallest reasonable operational burden. Target: **$0–1/month** steady state. Uptime and scale guarantees are **not** priorities; ease of redeploy and data safety **are**.

## Non-goals

- Horizontal scaling / high availability
- Multi-tenant support
- Zero-downtime deploys (a 3-second restart is fine)
- Observability stack (logs via `journalctl` are sufficient)
- Separate infrastructure for staging — superseded 2026-10-19: staging now runs
  as a second Docker Compose project on the production VM. See
  `docs/adr/0033-staging-environment-on-the-production-vm.md` and the
  "Deploy flow" section below.

## Architecture

```
https://jarvis-<you>.duckdns.org
                  │  (DNS: DuckDNS A record → VM static IP)
                  ▼
GCE e2-micro VM (us-central1, always-free tier)
├── Caddy (systemd) :80 :443  ── auto-TLS via Let's Encrypt
│       └── reverse-proxy → 127.0.0.1:8000
│
├── Docker container: jarvis  (managed by docker-compose via systemd unit)
│       ├── FastAPI on :8000, serves /api/* + static frontend
│       ├── mounts /mnt/data (secondary persistent disk) → /data
│       └── env from /etc/jarvis/.env (populated from Secret Manager at boot)
│
└── systemd timer: jarvis-backup.timer → daily
        └── gcloud storage cp /mnt/data/jarvis.db gs://jarvis-<you>-backups/YYYY-MM-DD.db

Supporting GCP resources (all in one project):
  Artifact Registry ─ Docker image repo (private, regional)
  Secret Manager   ─ JWT_SECRET, LLM_API_KEY, LLM_MODEL, DUCKDNS_TOKEN, DUCKDNS_SUBDOMAIN, SMTP_* (optional)
  GCS bucket        ─ jarvis-<you>-backups  (14-day lifecycle, versioned)
  GCS bucket        ─ jarvis-<you>-tfstate  (Terraform remote state, versioned)
  Service accounts  ─ jarvis-vm (runtime), github-actions (WIF identity)
  Billing budget    ─ $5/mo alert via email
```

## Design decisions and rationale

### Single always-on VM over Cloud Run

- SQLite is the only persistent state. Cloud Run's scale-to-zero model would force either litestream-style WAL shipping or a migration to Cloud SQL (~$9/mo minimum), both of which add operational surface.
- e2-micro is free in `us-central1` / `us-west1` / `us-east1`. Latency to India is ~220 ms; acceptable because the app's critical interactions already include LLM calls in the 500–2000 ms range.
- No cold starts, trivial mental model.

### DuckDNS + Caddy over Cloudflare Tunnel

- DuckDNS is free and requires no domain purchase.
- Caddy auto-provisions a Let's Encrypt cert on first boot; renewal is automatic.
- Cloudflare Tunnel's main benefit (zero inbound ports) is a nice-to-have, not essential, for a solo app with a single authenticated user.

### Separate persistent disk for `/data`

- The VM boot disk and the data disk are separate `google_compute_disk` resources.
- `terraform destroy` with `-target=google_compute_instance.jarvis` can rebuild the VM while preserving the data disk.
- Data disk is `prevent_destroy = true` in Terraform; removing it requires explicit intent.

### GCS backups in addition to the persistent disk

- Persistent disks survive VM death but not zone failure, disk corruption, or accidental `rm`.
- Daily `sqlite3 .backup` → `gcloud storage cp` is ~1 s and negligible cost.
- 14-day lifecycle retention is enough for "I broke it Tuesday, restore Monday."

### Secret Manager over hard-coded secrets

- `JWT_SECRET`, `LLM_API_KEY`, `DUCKDNS_TOKEN` live in Secret Manager.
- VM service account has `roles/secretmanager.secretAccessor` scoped to only these secrets.
- `load-env.sh` on boot (and on systemctl restart) writes `/etc/jarvis/.env` from Secret Manager.
- Rotating a secret = update in Secret Manager + `make secret-rotate`.

### SMTP over env, not a transactional-email vendor

- Password reset emails a temporary password, so the VM needs outbound SMTP.
  Delivery is configured entirely by env vars (`SMTP_*`) sourced from Secret
  Manager — no vendor SDK, no API key beyond an SMTP credential. See
  `docs/adr/0036-temporary-password-reset.md`.
- SMTP is **optional at deploy time**: `load-env.sh` only writes the `SMTP_*`
  keys whose Secret Manager secret exists, so a deploy for an operator who has
  not configured email still succeeds. With no delivery path (no SMTP host and
  no outbox) `forgot-password` still returns its generic success, but the reset
  is a no-op: no temporary password is issued, the old password keeps working,
  and a warning is logged.
- Dev never touches a real server: `EMAIL_OUTBOX_DIR` writes each message as a
  `.eml` file instead.

### Workload Identity Federation for GitHub Actions

- No long-lived service-account JSON key stored in GitHub.
- OIDC trust: only pushes to this specific repo's `main` branch can mint a GCP token.
- Short-lived tokens (lifetime ≤ 1 hour).

### Both `make deploy` and GitHub Actions

- Local `make deploy` is the source of truth; `deploy.yml` calls the same `deploy.sh`.
- Day-to-day: push to main → CI deploys. Emergency: `make deploy` from the laptop.
- Neither path skips CI tests (`ci.yml` must pass before `deploy.yml` runs on push; `make deploy` refuses on a dirty tree or non-main branch by default).

## Repository layout

```
jarvis/
├── deploy/
│   ├── terraform/
│   │   ├── main.tf                    # providers, backend, locals
│   │   ├── variables.tf               # inputs
│   │   ├── network.tf                 # VPC firewall rules (22/80/443)
│   │   ├── compute.tf                 # VM, static IP, boot + data disks
│   │   ├── storage.tf                 # GCS backup bucket + lifecycle
│   │   ├── artifact_registry.tf       # private Docker repo
│   │   ├── secrets.tf                 # Secret Manager entries (values from tfvars)
│   │   ├── iam.tf                     # service accounts, WIF pool/provider
│   │   ├── budget.tf                  # $5/mo billing alert
│   │   ├── outputs.tf                 # ip, bucket, registry_url, wif_provider
│   │   └── terraform.tfvars.example
│   │
│   ├── vm/
│   │   ├── cloud-init.yaml            # first-boot orchestration
│   │   ├── Caddyfile                  # reverse proxy + TLS
│   │   ├── jarvis.service             # systemd unit for docker-compose
│   │   ├── jarvis-backup.service      # one-shot backup unit
│   │   ├── jarvis-backup.timer        # daily schedule
│   │   ├── backup.sh                  # sqlite3 .backup → GCS
│   │   ├── load-env.sh                # Secret Manager → /etc/jarvis/.env
│   │   ├── duckdns-update.sh          # periodic A-record refresh (safety net)
│   │   └── docker-compose.prod.yml    # production compose file
│   │
│   └── scripts/
│       ├── bootstrap.sh               # one-time: enable APIs, tfstate bucket, gh repo
│       ├── deploy.sh                  # make deploy implementation
│       ├── ssh.sh                     # ssh to production (Azure VM)
│       ├── staging-ssh.sh             # gcloud compute ssh to the GCP (staging) VM
│       ├── azure-db-restore.sh        # restore a GCS backup onto the Azure VM
│       └── db-pull.sh                 # snapshot the live prod DB locally
│
├── .github/workflows/
│   ├── ci.yml                         # lint + pytest + vitest (run on PR + push)
│   └── deploy.yml                     # build → push → restart (run on push to main)
│
├── .gitignore                         # extended: tfstate, tfvars, .env
├── .pre-commit-config.yaml            # detect-secrets, terraform fmt
├── Dockerfile                         # unchanged
├── docker-compose.yml                 # unchanged (local dev)
└── Makefile                           # extended with deploy targets
```

## Makefile surface

**One-time setup:**

| Target | Purpose |
|---|---|
| `make gcp-bootstrap` | Enable APIs, create tfstate bucket, create WIF pool, create GitHub repo |
| `make tf-init` | `terraform init` — safe to re-run |
| `make tf-plan` | Preview infra changes |
| `make tf-apply` | Provision everything |
| `make tf-destroy` | Default: `-target` VM only; flag `FULL=1` to destroy all |

**Day-to-day:**

| Target | Purpose |
|---|---|
| `make deploy` | Build linux/amd64, push to AR, restart VM service |
| `make deploy-tag TAG=abc1234` | Redeploy an earlier image tag (rollback) |
| `make sync-vm` | Refresh VM systemd units + env loaders (no restarts) |
| `make ssh` | SSH into the production (Azure) VM; `CMD='...'` runs one command |
| `make logs` | Tail production unit logs (journalctl -u jarvis -f) |
| `make status` | Production units, container, timers, disk, health |
| `make url` | Print the public URL |
| `make staging-ssh` · `staging-logs` · `staging-status` | Same for the GCP (staging) VM |

**Data ops:**

| Target | Purpose |
|---|---|
| `make db-backup` | Force a backup now |
| `make db-restore DATE=2026-05-05` | Restore a specific backup (prompts confirm) |
| `make db-pull` | Snapshot the live prod DB to `./data/prod-snapshot.db` |

**Secrets:**

| Target | Purpose |
|---|---|
| `make secret-set KEY=LLM_API_KEY VALUE=sk-...` | Create (if missing) or update a secret, push the prod env to Azure, restart |
| `make secret-rotate-jwt` | Generate new JWT, update, push, restart (invalidates sessions) |

## Deploy flow (push to main → staging; tag → production)

1. GitHub Actions `ci.yml` runs on `main`: ruff, pytest, vitest. Must pass.
2. `deploy-staging.yml` triggers on CI success (via `workflow_run`) or manual dispatch.
   It skips a commit main has already moved past: the newer commit's run deploys
   and tests everything it carries.
3. Workflow authenticates to GCP via the branch WIF provider (no stored JSON key).
4. `ci.yml`'s `image` job already built and pushed `sha-<full-sha>` while the tests
   ran; the deploy reuses it (building it only if missing) and moves the `staging`
   tag by pushing it over the registry API (`docker buildx imagetools create`),
   which the project-level writer role allows. When a commit's checks fail or its run is cancelled, CI deletes its image
   (`discard-image`; needs `roles/artifactregistry.repoAdmin` on the `jarvis`
   repository, granted in `deploy/terraform/artifact_registry.tf`).
5. It pins `sha-<full-sha>` in `/etc/jarvis-staging/image.env`, pre-pulls and restarts
   `jarvis-staging.service` — all three in a single SSH round-trip via
   `deploy/scripts/remote-deploy.sh` (a separate call per step cost ~9-13s of IAP
   tunnel setup each) — then smoke-tests `https://staging.jarvis-assist.help/api/health`.
   The pull always runs before the restart, so a failed/stalled pull leaves the old
   container serving its old image. The same call schedules a prune of images no
   container uses for 5 minutes later (`systemd-run`, sparing images built in the
   last 30 minutes), so reclaiming disk never delays a deploy.
   Once the deploy job is green, the same workflow runs the Playwright journeys
   (`e2e-staging.yml`, called as a job) against staging.
6. Docs-only pushes still build the image (so a later tag can promote it) but skip
   the VM restart, using the same deploy-path filter as before.
7. A `v*` release tag push runs `deploy-prod.yml`: it authenticates with the **tag-only**
   WIF provider, verifies the `sha-<full-sha>` image exists (i.e. CI + staging passed),
   pins it in `/etc/jarvis/image.env`, pre-pulls and restarts `jarvis.service` (one SSH
   round-trip), smoke-tests `https://jarvis-assist.help/api/health`, then prunes unused
   images. The same tag also runs `android-release.yml` to distribute the Android app.
8. Production never rebuilds from source: it promotes the image staging already built.

Both workflows share the `deploy` concurrency group because they share one VM and
one Docker daemon (in `deploy-staging.yml` it is on the deploy job, so the E2E
journeys don't hold the next deploy behind them). Deployment typically takes ~3–4 minutes end-to-end; the image
pull and the app's boot dominate, not the build.

Notes on the deploy step's non-obvious behaviours:

- **The pre-pull is bounded and retried.** Roughly 60% of historical deploys hit
  a ~300s stall where Artifact Registry leaves a single registry request
  unanswered on a healthy connection (no bytes, no daemon log), then the retried
  request succeeds in seconds. RCA on 2026-10-26 ruled out a stale connection
  pool, MTU blackholes and memory pressure — AR even closes idle connections at
  ~240s, so pooled connections cannot go stale over hours. `remote-deploy.sh`
  therefore gives attempts 60s / 120s / 120s deadlines (≤300s total): a stall
  now costs ~60s instead of ~320s, while a genuine cold pull of large layers can
  still finish across retries. Timed-out attempts drop socket/daemon state to
  `/var/log/jarvis-pull-diag-*.log` (registry IP, `ss -tinp`, docker journal) —
  collect those plus the run ID if opening a GCP support case. The unit is never
  restarted until a pull succeeds.
- **Registry auth skips gcloud.** The pull uses a short-lived OAuth token from the
  metadata server, written to a private `/run` Docker config, instead of
  `docker-credential-gcloud`: gcloud on this VM is a snap whose cold start costs
  1–60s and used to sit on every deploy's critical path.
- **`load-env.sh` talks to the Secret Manager API directly.** One metadata token
  and one connection-reusing `curl` call replace ~11 `gcloud secrets versions
  access` invocations, which took 20–60s per restart.

## VM first-boot (cloud-init)

1. Install `docker-ce`, `docker-compose-plugin`, `caddy`, `sqlite3`, `jq`.
2. Format (if unformatted) + mount `/dev/disk/by-id/...data-disk` at `/mnt/data` with `ext4`.
3. Configure docker to auth to Artifact Registry via the VM service account.
4. Run `load-env.sh` → writes `/etc/jarvis/.env` from Secret Manager.
5. Drop `/etc/caddy/Caddyfile` with the DuckDNS domain substituted.
6. Install systemd units: `jarvis.service`, `jarvis-backup.service`, `jarvis-backup.timer`, `duckdns-update.timer`.
7. `systemctl enable --now` all of the above plus caddy.

Cloud-init is idempotent: safe to re-run (e.g., on `terraform taint` of the VM without destroying the data disk).

## Secrets inventory

| Secret | Stored in | Used by |
|---|---|---|
| `JWT_SECRET` | Secret Manager | FastAPI (existing) |
| `LLM_API_KEY` | Secret Manager | LiteLLM (existing) |
| `LLM_MODEL` | Secret Manager | App config (existing) |
| `DUCKDNS_TOKEN` | Secret Manager | `duckdns-update.sh` |
| `DUCKDNS_SUBDOMAIN` | Secret Manager | `duckdns-update.sh`, Caddyfile template |
| `SMTP_HOST` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_PORT` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_USERNAME` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_PASSWORD` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_FROM` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_STARTTLS` | Secret Manager (operator-created, optional) | Password-reset email |
| `SMTP_SSL` | Secret Manager (operator-created, optional) | Password-reset email |

`terraform.tfvars` is the only place these are plaintext on disk, and it's `.gitignored`. Alternative: `TF_VAR_llm_api_key=...` env vars, which never touch disk.

The `SMTP_*` secrets are outside Terraform on purpose: email is optional, so
`make secret-set` creates them (and grants the VM service account access) only
when the operator configures a provider. See below.

## Email (SMTP) for password reset

Forgot-password emails a temporary password (ADR-0036), so production needs an
SMTP credential. Any provider works — a personal mailbox with an app password is
enough; `.env.example` lists Gmail / Fastmail / Postmark examples. The five
required secrets are `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`
and `SMTP_FROM`; `SMTP_STARTTLS` (default `true`) and `SMTP_SSL` (default
`false`) are optional overrides.

Each `make secret-set` call creates the Secret Manager secret if it is missing,
grants the VM service account `secretAccessor` on it (Terraform only binds
secrets Terraform manages), writes the new version, then runs `load-env.sh` and
restarts `jarvis.service` on the VM. Wrap `VALUE` in single quotes so your own
shell does not expand `$` or backticks; the target passes the value through
verbatim (`$`, spaces, quotes).

**1. Create the required secrets** (once, from a laptop with GCP access):

```bash
make secret-set KEY=SMTP_HOST     VALUE=smtp.fastmail.com
make secret-set KEY=SMTP_PORT     VALUE=587
make secret-set KEY=SMTP_USERNAME VALUE=you@example.com
make secret-set KEY=SMTP_PASSWORD VALUE='app-password-here'
make secret-set KEY=SMTP_FROM     VALUE='Jarvis <you@example.com>'
```

Use an app password, not your mailbox login password. Setting `SMTP_PASSWORD`
puts the value in shell history; prefix the command with a space (or set
`HISTCONTROL=ignorespace`) if that matters.

**2. Optional provider overrides.** Only when the provider differs from the
defaults (port 587 with STARTTLS, no implicit TLS):

```bash
make secret-set KEY=SMTP_STARTTLS VALUE=false   # e.g. port 465 implicit TLS
make secret-set KEY=SMTP_SSL      VALUE=true
```

**3. Re-provision the env scripts if they changed.** `make deploy` ships the
container image, not VM-side files; cloud-init only writes
`/opt/jarvis/load-env.sh` and `/opt/jarvis-staging/load-env.sh` on first boot.
Production on Azure does not use these loaders: run
`make azure-env-push && make azure-restart` there. On the GCP (staging) VM,
after deploying a change to them, run:

```bash
VM_NAME=$(cd deploy/terraform && terraform output -raw vm_name)
VM_ZONE=$(cd deploy/terraform && terraform output -raw vm_zone)

gcloud compute scp deploy/vm/load-env.sh \
  "${VM_NAME}:/tmp/load-env.sh.new" --zone="${VM_ZONE}" --tunnel-through-iap
gcloud compute scp deploy/vm/load-env-staging.sh \
  "${VM_NAME}:/tmp/load-env-staging.sh.new" --zone="${VM_ZONE}" --tunnel-through-iap

deploy/scripts/staging-ssh.sh --command='\
  sudo install -m 0755 /tmp/load-env.sh.new /opt/jarvis/load-env.sh && \
  sudo install -m 0755 /tmp/load-env-staging.sh.new /opt/jarvis-staging/load-env.sh && \
  rm -f /tmp/load-env.sh.new /tmp/load-env-staging.sh.new && \
  sudo /opt/jarvis-staging/load-env.sh && \
  sudo systemctl restart jarvis-staging.service'
```

This is the same "VM-side code does not auto-deploy" rule documented in
`deploy/runbooks/gcal-oauth.md`.

**4. Verify.** The production env file (Azure; `deploy/scripts/ssh.sh` is the
production helper) should contain the seven `SMTP_*` keys, and the running
container should see them:

```bash
deploy/scripts/ssh.sh --command='sudo grep -c "^SMTP_" /etc/jarvis/.env'
deploy/scripts/ssh.sh --command='sudo docker exec jarvis-jarvis-1 python -c "from app.config import settings; print(1 if settings.smtp_host else 0)"'
```

The first command prints `7` and the second prints `1`. Then trigger
`POST /api/auth/forgot-password` from the login page and expect the
temporary-password mail. If it prints `0`, either the secret is missing/has no
enabled version, the VM service account lacks `secretAccessor` (re-run
`make secret-set` for that key, which re-applies the binding), or
`/opt/jarvis/load-env.sh` is stale because the script changed and was not
re-provisioned (step 3). A stale script that probes optional secrets with
`gcloud secrets describe` also prints `0`: the VM role can read secret versions
but not the secret metadata, so re-provision from this checkout.

**Behaviour without a delivery path (no SMTP host, no outbox).** Deploys and
login keep working. `POST /api/auth/forgot-password` still returns its generic
200 (it must never reveal whether an account exists), but the reset is a
**no-op**: no mail is sent, no temporary password is generated, and the password
hash is left untouched, so the user's current password keeps working. A warning
is logged (without the message body). The reset only starts taking effect once
`SMTP_HOST` or `EMAIL_OUTBOX_DIR` is configured.

A *configured but broken* SMTP is different: the password is replaced before the
send fails, so a wrong credential or host can leave the user without the
temporary password they need. Verify with step 4 right after configuring.

**Local testing.** Set `EMAIL_OUTBOX_DIR` in your dev `.env` to a directory;
each outbound message is written there as a `.eml` file (openable in any mail
client) instead of being sent. The outbox counts as a delivery path, so resets
do change the password locally. Clear it between runs.

`PASSWORD_CHANGE_TOKEN_EXPIRY_MINUTES` (30) and
`PASSWORD_RESET_COOLDOWN_SECONDS` (60) are ordinary settings with defaults, not
secrets — override them in a dev `.env`; a production override would have to be
added to `deploy/vm/load-env.sh` (and re-provisioned).

Staging shares the same SMTP secrets (`load-env-staging.sh` reads them), so the
flow can be exercised at `https://staging.jarvis-assist.help` before a release.
Restart `jarvis-staging.service` after creating the secrets — its
`ExecStartPre` is what rewrites `/etc/jarvis-staging/.env`.

The five required secrets are five extra active Secret Manager versions; the
free tier covers six active versions, and beyond that they cost roughly
$0.06/version/month.

## Git / GitHub

- `bootstrap.sh` creates a private GitHub repo via `gh` CLI and pushes `main`.
- Branch protection on `main`: require `ci.yml` to pass. No PR-review requirement (solo).
- Repo variables (not secrets): `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_REGION`, `DUCKDNS_SUBDOMAIN`.
- Pre-commit hooks: `detect-secrets` (catches leaked API keys), `terraform fmt`.

## Cost model (us-central1, solo use)

| Item | Monthly cost |
|---|---|
| e2-micro VM (1 always-free instance/month) | $0 |
| 10 GB standard persistent disk (free tier covers 30 GB) | $0 |
| Static external IP (free while attached) | $0 |
| Artifact Registry (first 0.5 GB free, ~100 MB/image → ~4 images cached) | $0 |
| Secret Manager (6 active versions, free tier = 6) | $0 |
| GCS backups (~1 MB × 14 versions) | <$0.01 |
| Network egress to India (~1 GB/mo typical solo use) | ~$0.12 |
| **Total** | **~$0–1/mo** |

Billing budget of $5/mo with email alert catches surprises.

## Rollback & recovery

- **Bad deploy**: `make deploy-tag TAG=<prior-sha>` — Artifact Registry retains prior tags; this just restarts with the old image.
- **Corrupted DB**: `make db-restore DATE=YYYY-MM-DD` — stops jarvis, swaps `/mnt/data/jarvis.db`, restarts.
- **VM borked**: `terraform taint google_compute_instance.jarvis && make tf-apply` — data disk persists; new VM boots and mounts it.
- **Zone outage / disk failure**: re-provision VM in another zone with `terraform apply -var zone=us-central1-b`; `make db-restore DATE=<yesterday>` from GCS.

## Security posture

- VM firewall: only 22 (SSH from anywhere; relies on IAM SSH), 80 (Caddy HTTP→HTTPS redirect), 443 (Caddy HTTPS).
- SSH: GCP IAM-based (`gcloud compute ssh`); no password auth, no shared keys.
- App auth: existing JWT+bcrypt login. The login page is internet-reachable by design (single-user mobile app).
- Secrets: never in git, never in environment variables visible to non-root on the VM.
- VM service account: scoped to `artifactregistry.reader`, `secretmanager.secretAccessor` on specific secrets, `storage.objectCreator` on the backup bucket only.

## Open questions

1. **Healthcheck endpoint**: Does FastAPI expose a `/healthz` or similar? If not, the smoke test in `deploy.yml` needs to hit `/` and accept any 2xx. The implementation plan will check and, if missing, add a minimal `GET /healthz`.
2. **First-user bootstrap**: Existing app allows self-registration. Confirm whether that should be locked down (e.g., only allow one registration total) before going public on the internet. **Not blocking deployment** — registration disable can ship as a follow-up.

## Implementation order

1. Wire the local Docker build chain (already works via existing Dockerfile — spot-check).
2. Bootstrap script + Terraform skeleton (providers, state, a stub VM).
3. Cloud-init + systemd units on the VM.
4. Caddy + DuckDNS + TLS working end-to-end.
5. Secret Manager integration.
6. Backup timer + GCS bucket + `db-restore` path.
7. Artifact Registry + `make deploy`.
8. WIF + GitHub Actions `deploy.yml`.
9. Pre-commit, `.gitignore`, README updates.
10. First real deploy, end-to-end smoke test.

Each step ends in a verifiable state (SSH works, VM healthy, URL serves, etc.). Fleshed out in the implementation plan.
