# Staging environment on the production VM

We added a staging environment so that a commit landing on `main` is deployed and exercised somewhere before it can reach production. Production now deploys only when a `web-v*` release tag is pushed; pushes to `main` deploy staging.

The environment runs as a **second Docker Compose project on the existing production VM**, not on a second VM or a serverless platform. It has its own systemd unit (`jarvis-staging.service`), port (`127.0.0.1:8001`), SQLite database (`/mnt/data/staging/jarvis.db`), env file (`/etc/jarvis-staging/.env`), and Caddy site block (`staging.jarvis-assist.help`). It uses the same Artifact Registry image repository as production.

## Why not a separate VM or serverless

The monthly cost target was $0. A second `e2-micro` is not covered by the GCP always-free tier (one free instance per billing account, already used by production), so it would add roughly $7/month. AWS Lambda is a poor fit: SQLite needs a persistent filesystem, the APScheduler jobs need a long-running process, and a Lambda runtime is not the deployment path production uses. Google Cloud Run is a better serverless fit, but its filesystem is ephemeral, so staging data would reset on every cold start unless we added Litestream and a GCS bucket — more moving parts than this environment justified.

The production VM is an `e2-micro` with ~960 MB RAM; production's container uses ~370 MB. Staging is capped at 480 MB (`mem_limit` in `docker-compose.staging.yml`) and the data disk carries a 1 GB swapfile, so a staging regression can spill or be OOM-killed inside its own cgroup without taking production down.

## Secrets

Staging shares the production LLM key, Google OAuth client, VAPID keys, and comment-attachment bucket, but derives a **distinct `JWT_SECRET`** from the production secret via HMAC-SHA256 (`load-env-staging.sh`). This keeps staging at $0 of new Secret Manager cost: production-issued tokens are not valid on staging and vice versa, and rotating the production JWT also rotates staging's.

## Deploy pipeline

- `deploy-staging.yml` runs after a successful CI run on `main` (and on manual dispatch). It builds `sha-<full-sha>` + `staging` tags, pins the SHA in `/etc/jarvis-staging/image.env`, pre-pulls, restarts the staging unit, and smoke-tests `https://staging.jarvis-assist.help/api/health`.
- `deploy-prod.yml` runs only on `web-v*` tag pushes. It **promotes** the image staging already built — it never rebuilds — and fails if no image exists for the tagged commit, which proves the commit passed CI and made it through the staging pipeline.
- Both workflows use one concurrency group (`deploy`), because they share a VM and a Docker daemon.
- The production deploy identity uses a **tag-only WIF provider** (`github-tags`). Branch refs cannot mint production credentials; the branch provider is used for staging.

Docs-only changes still build an image on `main` (so a later release tag can promote it) but skip the staging VM restart via the existing deploy-path filter.

## Consequences

- Staging does not exercise VM boot/cloud-init, Caddy process management, or infrastructure changes. It does exercise the image build, migrations, app startup, systemd unit, compose file, and reverse proxy — the failure modes that actually reach production.
- A bad staging migration can only touch the staging SQLite file; production's database is a separate path on the same disk.
- Staging and production share a kernel and disk. Disk exhaustion remains a shared failure mode; the deploy pipeline prunes unused images after each successful deploy.

## Manual setup steps

1. Add a DNS `A` record: `staging.jarvis-assist.help` → the VM's static IP (`terraform output vm_public_ip`).
2. Add `https://staging.jarvis-assist.help/auth/google/callback` to the Google OAuth client's authorized redirect URIs.
3. Run `make staging-setup` once on an already-running VM (cloud-init carries the same setup for rebuilt VMs).
