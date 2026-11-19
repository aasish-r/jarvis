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

# Production itself runs on Azure; see "Production on Azure" below.
```

## Day to day

| Task | Command |
|------|---------|
| Deploy main → staging | push to main (CI auto-deploys) or `make deploy` |
| Release web + app to production | `git tag v1.2.0 && git push origin v1.2.0` |
| Promote an existing image manually | `make deploy-prod` after the SHA is in `main` |
| Deploy an image without rebuilding (rollback) | `make deploy-tag TAG=v1.1.0` |
| SSH to prod (Azure) | `make ssh` · one command: `make ssh CMD='sudo docker ps'` |
| SSH to staging (GCP) | `make staging-ssh` · `make staging-ssh CMD='...'` |
| Tail prod logs | `make logs` (`FOLLOW=0 LINES=200`, `UNIT=caddy`) |
| Tail staging logs | `make staging-logs` · Cloud Logging: `make staging-logs-cloud SINCE=1h` |
| Health      | `curl $(make url)/api/health` · `curl $(make staging-url)/api/health` |
| Service status | `make status` (prod) · `make staging-status` |
| Backup now  | `make db-backup` |
| Restore     | `make db-restore DATE=2026-05-05` (or `LATEST=1`) |
| Local copy of prod DB | `make db-pull` (live snapshot → `data/prod-snapshot.db`) |
| Staging VM disk | `make staging-prune-dry` · `make staging-prune` |
| Rotate JWT  | `make secret-rotate-jwt` |
| Set secret  | `make secret-set KEY=LLM_API_KEY VALUE=sk-...` (then pushes the prod env to Azure and restarts) |
| Google Calendar runbook | `cat deploy/runbooks/gcal-oauth.md` |

## Staging

Staging runs as a second Docker Compose project on the GCP VM (which hosted
production until the Azure cutover)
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

## Production on Azure

Production runs on an **Azure free-account VM in `southindia`** (`Standard_B2ats_v2`,
2× 64 GiB premium disks, static IPv4); **staging stays on the GCP VM** and is
untouched. GCP production is stopped (not destroyed) at cutover and remains the
rollback path. Cost: the 12-month free account covers the VM, disks and egress;
the only billed line is the static public IPv4 (~$4/month). Full procedure, costs,
backup/restore and rollback: `docs/runbook/production-azure.md`. ADR:
`docs/adr/0048-production-on-azure-free-tier-with-gcp-staging.md`.

The unprefixed operator targets (`make ssh`, `logs`, `status`, `url`,
`db-backup`, `db-restore`, `db-pull`) reach the Azure VM through the same
`deploy/scripts/azure-*` scripts as the `azure-*` targets below. They find the
VM from the `deploy/azure` Terraform outputs when that local state is on the
machine, otherwise from the Azure CLI (`az login`) and the
`deploy/azure/variables.tf` defaults. `staging-*` targets reach the GCP VM.

### Azure command reference

| Task | Command |
|---|---|
| Preflight (az login, providers, Basv2 vCPU quota) | `make azure-preflight` |
| Provision / change infra | `make azure-init` · `make azure-plan` · `make azure-apply` · `make azure-output` |
| Refresh VM-side files/units (no restarts) | `make azure-bootstrap` |
| Push secrets + GCP runtime key from Secret Manager | `make azure-env-push` |
| Deploy the current image (`TAG=` or `BUILD=1`) | `make azure-deploy` |
| SSH / status / health / logs / restart | `make azure-ssh` · `azure-status` · `azure-health` · `azure-logs` · `azure-restart` |
| Backup / restore | `make azure-backup` · `make azure-db-restore DATE=YYYY-MM-DD` |
| One-time GCP → Azure DB migration | `make azure-db-migrate` |
| Cutover | `make azure-cutover-verify` → `make azure-cutover-finalize` |
| Rollback to GCP | `make azure-rollback` |

Images keep being built and pushed to GCP Artifact Registry by CI; the Azure VM
pulls them **anonymously**, so the repository must be made publicly readable once
(one-time `gcloud artifacts repositories add-iam-policy-binding … --member=allUsers`,
see the runbook — image contents become public, no secrets are in it). The
production deploy workflow selects its target from the repository variable
`PROD_DEPLOY_TARGET` (`unset`/`gcp` = original behavior, `azure` = the new VM).

## Tear down

```bash
# VM only (keeps data disk, bucket, secrets — rebuild VM later)
make tf-destroy

# Everything
make tf-destroy FULL=1
# Data disk is prevent_destroy=true; to really delete it, remove that
# lifecycle block in compute.tf first.

# Azure production stack (local state in deploy/azure):
make azure-destroy
# The Azure data disk also has prevent_destroy=true; remove that block in
# deploy/azure/compute.tf first if you really want the disk deleted.
```
