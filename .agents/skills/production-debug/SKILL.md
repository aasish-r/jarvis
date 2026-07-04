---
name: production-debug
description: >
  Debug production issues on the GCP-hosted Jarvis instance. Use whenever the user
  reports a production bug, server error, 500, or says "in production X is broken."
  Also use when you need to pull the production DB, check remote logs, or verify a
  fix is deployed. Triggers on phrases like "production error," "live site," "deployed
  version," "check production logs," or any bug report mentioning the running app.
---

# Production Debugging

## Quick Reference

| Action | Command |
|---|---|
| Tail recent app logs | `make logs` or `make logs-cloud LINES=200` |
| SSH into VM | `make ssh` or `make ssh -- --command='...'` |
| Pull live DB locally | `make db-pull` |
| Check service status | `make status` |
| Get production URL | `make url` |
| On-demand DB backup | `make db-backup` |

All `make` targets SSH to the GCP VM automatically via IAP tunnel — no external IP needed.

## Debugging Workflow

### 1. Reproduce or locate the error

Start by checking production logs for the error. Use time-based filtering:

```bash
# Last 100 lines (default)
make logs

# Last 200 lines
make logs-cloud LINES=200

# Specific time window (last 30 min)
make logs-cloud SINCE=30m
```

If the user reports a specific endpoint or action (e.g. "approve button gives 500"), search for that pattern:

```bash
make ssh -- --command='sudo docker logs jarvis-jarvis-1 --tail 1000 2>&1 | grep -B 2 -A 20 "500\|IntegrityError\|Traceback"'
```

### 2. Inspect the data

For data-dependent bugs, pull the production DB and query locally:

```bash
make db-pull  # copies /mnt/data/jarvis.db → data/jarvis.db
```

Then use `sqlite3` to inspect the relevant records:

```bash
sqlite3 data/jarvis.db "SELECT * FROM <table> WHERE <condition>;"
```

### 3. Fix and test locally

- Write the fix in the codebase
- Run linters: `cd backend && uv run ruff check . && uv run ruff format .` and `cd frontend && npm run lint`
- Run relevant tests
- Commit and push — the deploy pipeline handles the rest

### 4. Verify the fix landed

After push, confirm the fix is deployed:

```bash
make logs-cloud SINCE=5m  # check for new deploy + health
```

## Key Infrastructure Facts

- **VM:** GCP Compute Engine, zone `us-central1-a`, project `jarvis-495510`
- **Domain:** `jarvis-assist.help` (DuckDNS fallback: `jarvis-ar.duckdns.org`)
- **Service:** `jarvis.service` (systemd oneshot that runs `docker compose up -d`)
- **Container name:** `jarvis-jarvis-1` (docker-compose naming)
- **Database:** SQLite at `/mnt/data/jarvis.db` on host, mounted into container at `/data`
- **Reverse proxy:** Caddy on ports 80/443, proxies to `127.0.0.1:8000`
- **Secrets:** GCP Secret Manager, loaded via `/opt/jarvis/load-env.sh`
- **Image:** Google Artifact Registry, multi-arch `linux/amd64`
- **Backup:** GCS bucket at `gs://<bucket>/YYYY-MM-DD.db` (daily via `jarvis-backup.timer`)

## Common Pitfalls

### Systemd logs vs Docker logs

`journalctl -u jarvis` shows **container lifecycle** messages (start/stop/restart). For **application-level** errors (tracebacks, 500s, SQL errors), you need Docker logs directly:

```bash
make ssh -- --command='sudo docker logs jarvis-jarvis-1 --tail 500'
```

### SQLite's permissive types

SQLite doesn't enforce column types strictly. A NOT NULL constraint failure means the column value was literally `None`/`null`, not a type mismatch. The fix is usually a null guard (`value or default`) rather than type conversion.

### LLM-extracted data is untrusted

Data from AI extraction (journal entries, suggestions) can have unexpected shapes — null where you expect a string, extra fields, missing fields. Always guard with `or` fallbacks and handle `parsed_data` being `None`.

### detect-secrets pre-commit hook

Test files with `password:` in JSON payloads will trigger the detect-secrets hook. Add `# pragma: allowlist secret` to the line to suppress false positives.
