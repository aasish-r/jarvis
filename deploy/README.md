# Jarvis Deployment

One-page operator's reference. See the design spec for rationale:
`docs/superpowers/specs/2026-05-06-deployment-design.md`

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

# 5. First deploy
make deploy

# 6. Open the URL
make url
```

## Day to day

| Task | Command |
|------|---------|
| Deploy main | push to main (CI auto-deploys) or `make deploy` |
| Rollback    | `make deploy-tag TAG=<short-sha>` |
| SSH         | `make ssh` |
| Tail logs   | `make logs` |
| Health      | `curl $(make url)/api/health` |
| Backup now  | `make db-backup` |
| Restore     | `make db-restore DATE=2026-05-05` |
| Local copy of prod DB | `make db-pull` |
| Rotate JWT  | `make secret-rotate-jwt` |
| Set secret  | `make secret-set KEY=LLM_API_KEY VALUE=sk-...` |
| Google Calendar runbook | `cat deploy/runbooks/gcal-oauth.md` |

## Tear down

```bash
# VM only (keeps data disk, bucket, secrets — rebuild VM later)
make tf-destroy

# Everything
make tf-destroy FULL=1
# Data disk is prevent_destroy=true; to really delete it, remove that
# lifecycle block in compute.tf first.
```
