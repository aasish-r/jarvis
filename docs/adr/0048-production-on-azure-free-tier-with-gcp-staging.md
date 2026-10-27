# Production moves to an Azure free-account VM; GCP keeps staging

Production now runs on an **Azure free-account VM in `southindia`** instead of the
GCP always-free `e2-micro` in `us-central1`. Staging stays exactly where it was:
a second Docker Compose project on the GCP VM (`jarvis-staging.service`,
`staging.jarvis-assist.help`). GCP production is stopped, not destroyed, at
cutover and remains the rollback path for at least a few weeks.

The domain does not change (`jarvis-assist.help`), so Google OAuth redirect URIs,
VAPID/web-push keys, the JWT secret and existing browser sessions keep working.
No application code changes are needed.

## Why cross-provider rather than one cloud

The GCP always-free tier covers exactly one `e2-micro` per billing account, and
production already occupies it; staging lives on that same VM as a second compose
project (ADR-0033). A second free GCP VM is not available. Azure's 12-month free
account covers one `B2ats_v2` (2 vCPU, 1 GiB) plus two 64 GiB P6 premium disks,
which are enough for SQLite + swap with more disk I/O headroom than the GCP
`pd-standard` disk. `southindia` measured ~46 ms TCP RTT from the operator's
machine vs ~69 ms for `centralindia` and ~220 ms to the US GCP VM. The only billed
line is the static IPv4 (~$4/month — public IPs are not part of the free grant);
everything else is inside the free allowances.

## Consequences / decisions

- **Image delivery**: CI still builds once and pushes `sha-<full-sha>` to GCP
  Artifact Registry. The Azure VM has no GCP identity, so the repository is made
  anonymously pullable (one-time `allUsers → roles/artifactregistry.reader`). This
  exposes the image contents (app code) publicly; the image contains no secrets.
  The alternative — mirroring to GHCR — needs a pull credential on the VM and was
  rejected as more moving parts. The deploy workflow runs an anonymous-token +
  manifest preflight and fails with the exact fix if the repository is private.
- **Secrets**: GCP Secret Manager stays the single source of truth. The Azure VM
  has no metadata-server identity, so `/etc/jarvis/.env` is rendered on the
  operator's laptop by `make azure-env-push` and streamed over SSH; the VM's
  `ExecStartPre` only validates that the files exist.
- **GCP integrations that need credentials on Azure**: comment attachments live in
  GCS, and they are read/written through Application Default Credentials. A
  dedicated GCP service-account JSON key (`jarvis-azure-runtime`, comments bucket
  objectAdmin, backups bucket objectUser) is placed at `/etc/jarvis/gcp-sa.json`
  (0600) and mounted into the container. The same key makes GCS the **default DB
  backup target**, preserving the existing bucket history and the `make db-pull` /
  `make db-restore` path. The Terraform-provisioned Azure Blob container remains as
  an optional second target (`backup_target = "azure"`, 14 daily + 6 weekly).
- **Cutover, not migration tooling**: SQLite has no replication, so the move is one
  brief write pause (`make azure-db-migrate`), a DNS switch, then
  `make azure-cutover-finalize`, which disables only the GCP production units and
  flips the repository variable `PROD_DEPLOY_TARGET` to `azure`. Tag deploys keep
  working unchanged when that variable is unset or `gcp`.
- **Rollback**: `deploy/scripts/azure-rollback.sh` flips DNS, the deploy variable
  and the GCP units back; `--with-db` copies the Azure database to GCP so nothing
  written on Azure is lost. The GCP data disk and GCS backup history are the
  data safety net throughout.
- **12-month horizon**: the free services expire after a year (≈$32/month
  afterwards). The planned options are to accept the bill, shrink the disks, or
  move production back to the GCP `e2-micro` using the rollback procedure.
