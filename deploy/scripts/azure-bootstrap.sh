#!/usr/bin/env bash
# Install/refresh the VM-side files and units on the live Azure VM.
#
# Idempotent and disruption-free: it copies files, runs daemon-reload and starts
# the operational timers. It never starts/stops jarvis.service or caddy.service
# (deploys and the cutover own those transitions).
#
# cloud-init only runs on first boot, so this is how changes to
# deploy/azure/vm/** reach a running VM.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

echo "==> Waiting for the VM (first boot installs Docker/Caddy/CLIs; up to ~15 min)"
azure_wait_for_ssh 900
# cloud-init status --wait exits non-zero on errors; show it but do not abort:
# a partially failed cloud-init is exactly when bootstrap is needed.
azure_ssh 'sudo timeout 1200 cloud-init status --wait || true'

echo "==> Rendering backup.env from Terraform outputs"
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
cat > "$tmpdir/backup.env" <<EOF
# Rendered by deploy/scripts/azure-bootstrap.sh from Terraform outputs.
BACKUP_TARGET=$(azure_tf_output backup_target)
GCS_BACKUP_BUCKET=$(azure_tf_output gcs_backup_bucket)
GCP_PROJECT=$(azure_tf_output gcp_project_id)
AZURE_STORAGE_ACCOUNT=$(azure_tf_output storage_account)
AZURE_BACKUP_CONTAINER=backups
DB_PATH=/mnt/data/jarvis.db
EOF

echo "==> Packing deploy/azure/vm files"
cp "$REPO_ROOT"/deploy/azure/vm/*.sh \
   "$REPO_ROOT"/deploy/azure/vm/*.yml \
   "$REPO_ROOT"/deploy/azure/vm/*.timer \
   "$REPO_ROOT"/deploy/azure/vm/*.service \
   "$REPO_ROOT"/deploy/azure/vm/Caddyfile \
   "$REPO_ROOT"/deploy/azure/vm/caddy.logrotate \
   "$REPO_ROOT"/deploy/azure/vm/daemon.json \
   "$REPO_ROOT"/deploy/azure/vm/sysctl.conf \
   "$REPO_ROOT"/deploy/azure/vm/journald.conf \
   "$REPO_ROOT"/deploy/azure/vm/apt-no-auto-upgrades.conf \
   "$REPO_ROOT"/deploy/vm/duckdns-update.sh \
   "$REPO_ROOT"/deploy/vm/duckdns-update.service \
   "$REPO_ROOT"/deploy/vm/duckdns-update.timer \
   "$tmpdir/"

echo "==> Uploading payload"
tar czf - -C "$tmpdir" . | azure_ssh '
  sudo rm -rf /tmp/jarvis-bootstrap &&
  sudo mkdir -p /tmp/jarvis-bootstrap &&
  sudo tar xzf - -C /tmp/jarvis-bootstrap
'

echo "==> Applying bootstrap on the VM"
azure_ssh 'sudo bash /tmp/jarvis-bootstrap/bootstrap.sh /tmp/jarvis-bootstrap'

echo
echo "Bootstrap complete. Next: make azure-env-push (secrets) then make azure-deploy (first image)."
