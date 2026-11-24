---
name: production-debug
description: >
  Debug production issues on the live Jarvis instance (Azure VM `jarvis-prod`;
  staging is the GCP VM). Use whenever the user reports a production bug, server
  error, 500, or says "in production X is broken." Also use when you need to pull
  the production DB, check remote logs, or verify a fix is deployed. Triggers on
  phrases like "production error," "live site," "deployed version," "check
  production logs," or any bug report mentioning the running app.
---

# Production Debugging

Production runs on an **Azure VM** (`jarvis-prod`, `southindia`). The GCP VM runs
**staging only**. The unprefixed `make` targets reach production; `staging-*`
targets reach the GCP VM. See [ADR-0048](../../../docs/adr/0048-production-on-azure-free-tier-with-gcp-staging.md) for why.

## Quick Reference

| Action | Production (Azure) | Staging (GCP) |
|---|---|---|
| Service status (read-only) | `make status` | `make staging-status` |
| Health report | `make azure-health` | `curl $(make staging-url)/api/health` |
| Unit logs (journald) | `make logs FOLLOW=0 LINES=200` | `make staging-logs` / `make staging-logs-cloud SINCE=30m` |
| Run one command on the VM | `make ssh CMD='...'` | `make staging-ssh CMD='...'` |
| Interactive shell | `make ssh` | `make staging-ssh` |
| Pull the live DB locally | `make db-pull` → `data/prod-snapshot.db` | — |
| URL | `make url` | `make staging-url` |
| On-demand DB backup | `make db-backup` | — |

How the prod targets find the VM (`deploy/scripts/azure-lib.sh`): the Azure
Terraform outputs if `deploy/azure` state is on this machine, otherwise the Azure
CLI (needs `az login`), otherwise a DNS lookup of `jarvis-assist.help` (its A
record is the VM's static IP; one line on stderr says the fallback was used, so
the targets work when the tenant blocks `az login`). The admin user and SSH key
(`~/.ssh/jarvis_azure_ed25519`) come from the `deploy/azure/variables.tf`
defaults. SSH is key-only and the NSG only
admits the operator's IP (`ssh_cidr`), so a timeout usually means the laptop's
public IP changed. Override with `AZURE_VM_HOST` / `AZURE_VM_USER` / `AZURE_SSH_KEY`.

Staging targets read `deploy/terraform` outputs (remote state): run
`make tf-init PROJECT_ID=<project>` once per checkout, or set `GCP_VM_NAME` and
`GCP_VM_ZONE`.

## Debugging Workflow

### 1. Reproduce or locate the error

`journalctl -u jarvis` on the VM only shows container lifecycle. Application
errors (tracebacks, 500s, SQL errors) are in the container log:

```bash
make ssh CMD='sudo docker logs jarvis-jarvis-1 --since 30m 2>&1 | tail -300'
```

If the user reports a specific endpoint or action (e.g. "approve button gives 500"), search for that pattern:

```bash
make ssh CMD='sudo docker logs jarvis-jarvis-1 --since 24h 2>&1 | grep -B 2 -A 20 -E "500|IntegrityError|Traceback"'
```

Azure keeps container logs locally (json-file driver, 3 × 10 MB). There is no
Cloud Logging for production; `make staging-logs-cloud` only covers the GCP VM
(and pre-cutover production with `SERVICE=jarvis`).

### 2. Inspect the data

For data-dependent bugs, pull a consistent snapshot of the live DB and query locally:

```bash
make db-pull   # /mnt/data/jarvis.db on the Azure VM -> data/prod-snapshot.db
sqlite3 data/prod-snapshot.db "SELECT * FROM <table> WHERE <condition>;"
```

`db-pull` is read-only for production (SQLite online backup into a temp file on
the VM, copied down, temp file removed).

### 3. Fix and test locally

- Write the fix in the codebase
- Run linters: `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`
- Run relevant tests
- Commit and push. `main` deploys to staging; a release tag promotes to production.

### 4. Verify the fix landed

```bash
make status                      # "pinned image" shows the deployed tag
make logs FOLLOW=0 LINES=50      # recent restart of jarvis.service
curl -fsS $(make url)/api/health
```

## Key Infrastructure Facts

- **VM:** Azure `vm-jarvis-prod` (hostname `jarvis-prod`), resource group `rg-jarvis-prod`, region `southindia`, `Standard_B2ats_v2`. Infra: `deploy/azure/` (local Terraform state). Runbook: `docs/runbook/production-azure.md`.
- **Domain:** `jarvis-assist.help` (A record at GoDaddy → Azure static IP; DuckDNS fallback `jarvis-ar.duckdns.org`)
- **Service:** `jarvis.service` (systemd oneshot that runs `docker compose up -d`); also `jarvis-backup.timer`, `jarvis-watchdog.timer`, `jarvis-prune.timer`
- **Container name:** `jarvis-jarvis-1` (docker-compose naming)
- **Database:** SQLite at `/mnt/data/jarvis.db` on the host (data disk), mounted into the container at `/data`
- **Reverse proxy:** Caddy on ports 80/443, proxies to `127.0.0.1:8000`
- **Secrets:** GCP Secret Manager remains the source of truth; `make azure-env-push` renders `/etc/jarvis/.env` on the VM (then `make azure-restart`). `/opt/jarvis/load-env.sh` on Azure only validates.
- **Image:** Google Artifact Registry (pulled anonymously by the Azure VM)
- **Backup:** GCS bucket `gs://<gcs_backup_bucket>/YYYY-MM-DD.db` (daily via `jarvis-backup.timer`)
- **Staging:** GCP e2-micro `jarvis-vm` (`us-central1-a`), `jarvis-staging.service`, `staging.jarvis-assist.help`

## Common Pitfalls

### SQLite's permissive types

SQLite doesn't enforce column types strictly. A NOT NULL constraint failure means the column value was literally `None`/`null`, not a type mismatch. The fix is usually a null guard (`value or default`) rather than type conversion.

### LLM-extracted data is untrusted

Data from AI extraction (journal entries, suggestions) can have unexpected shapes — null where you expect a string, extra fields, missing fields. Always guard with `or` fallbacks and handle `parsed_data` being `None`.

### detect-secrets pre-commit hook

Test files with `password:` in JSON payloads will trigger the detect-secrets hook. Add `# pragma: allowlist secret` to the line to suppress false positives.
