# Jarvis Deployment

One-page operator's reference.

## First time

```bash
# 1. Create GCP project, link billing, auth
gcloud projects create jarvis-<you>-prod
gcloud beta billing projects link jarvis-<you>-prod --billing-account=<ID>
gcloud auth application-default login

# 2. Sign up at duckdns.org, grab subdomain + token

# 3. Fill in tfvars
cp deploy/terraform/terraform.tfvars.example deploy/terraform/terraform.tfvars
$EDITOR deploy/terraform/terraform.tfvars

# 4. Bootstrap + apply
make gcp-bootstrap PROJECT_ID=jarvis-<you>-prod
make tf-init       PROJECT_ID=jarvis-<you>-prod
make tf-apply

# 5. First deploy (staging)
make deploy

# 6. Install the staging service on the VM (idempotent; also in cloud-init
#    for future VM rebuilds). Do this once on an existing VM.
make staging-setup

# 7. Manual, one-time: DNS + OAuth
#    - GoDaddy: A record  staging  ->  VM IP
#      (cd deploy/terraform && terraform output -raw vm_public_ip)
#    - Google Cloud Console: add
#      https://staging.jarvis-assist.help/auth/google/callback
#      to the OAuth client's authorized redirect URIs

# 8. Open the URLs
make url           # production
make staging-url   # staging
```

## Day to day

| Task | Command |
|------|---------|
| Deploy main → staging | push to main (CI auto-deploys) or `make deploy` |
| Release web + app to production | `git tag v1.2.0 && git push origin v1.2.0` |
| Promote an existing image manually | `make deploy-prod` after the SHA is in `main` |
| Deploy an image without rebuilding (rollback) | `make deploy-tag TAG=v1.1.0` |
| SSH         | `make ssh` |
| Tail prod logs | `make logs` |
| Tail staging logs | `make staging-logs` |
| Health      | `curl $(make url)/api/health` · `curl $(make staging-url)/api/health` |
| Service status | `make status` (caddy, jarvis, jarvis-staging, timers) |
| Backup now  | `make db-backup` |
| Restore     | `make db-restore DATE=2026-05-05` |
| Local copy of prod DB | `make db-pull` |
| Rotate JWT  | `make secret-rotate-jwt` |
| Set secret  | `make secret-set KEY=LLM_API_KEY VALUE=sk-...` |
| Google Calendar runbook | `cat deploy/runbooks/gcal-oauth.md` |

## Staging

Staging runs as a second Docker Compose project on the production VM
(`jarvis-staging.service`, port 8001, `staging.jarvis-assist.help`). It has its
own SQLite file at `/mnt/data/staging/jarvis.db` and its own env file at
`/etc/jarvis-staging/.env`. The deploy workflow builds every push to `main`
(tag `sha-<sha>` + `staging`) and restarts the staging unit; the production
workflow promotes that same image when a `v*` release tag is pushed. The same
tag also distributes the Android app. See
`docs/adr/0033-staging-environment-on-the-production-vm.md`.

Staging shares the production LLM key, OAuth client, VAPID keys and comment
bucket; only `JWT_SECRET` differs (derived from the production secret), so
production sessions are not valid on staging.

## Tear down

```bash
# VM only (keeps data disk, bucket, secrets — rebuild VM later)
make tf-destroy

# Everything
make tf-destroy FULL=1
# Data disk is prevent_destroy=true; to really delete it, remove that
# lifecycle block in compute.tf first.
```
