#!/usr/bin/env bash
# Restore a GCS backup into the Azure VM's /mnt/data/jarvis.db.
#
# The Azure VM writes to the same GCS bucket (and object naming) the GCP VM used,
# so the existing bucket history is directly restorable here:
#
#   make azure-db-restore DATE=2026-10-20
#   make azure-db-restore LATEST=1
#
# The download runs ON the VM using /etc/jarvis/gcp-sa.json (gcloud auth
# activate-service-account), so no laptop-side tunnel is needed.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

BUCKET="${GCS_BACKUP_BUCKET:-$(azure_tf_output_quiet gcs_backup_bucket || azure_tf_var_default gcs_backup_bucket)}"
GCP_PROJECT="${GCP_PROJECT:-$(azure_tf_output_quiet gcp_project_id || azure_tf_var_default gcp_project_id)}"

if [[ -n "${LATEST:-}" ]]; then
  require_gcloud
  DATE="$(gcloud storage ls "gs://${BUCKET}/" 2>/dev/null | sed -E 's#.*/([0-9]{4}-[0-9]{2}-[0-9]{2})\.db$#\1#' | sort | tail -1)"
fi
: "${DATE:?Set DATE=YYYY-MM-DD (or LATEST=1)}"

echo "Restore plan:"
echo "  source: gs://${BUCKET}/${DATE}.db"
echo "  target: ${AZURE_VM_HOST}:/mnt/data/jarvis.db  (current DB moved aside)"
confirm "Overwrite the production database on the Azure VM?" || { echo "Aborted."; exit 1; }

azure_ssh "sudo bash -s -- $(printf '%q ' "$BUCKET" "$DATE" "$GCP_PROJECT")" <<'REMOTE'
set -euo pipefail
bucket="$1"
date="$2"
project="$3"
key=/etc/jarvis/gcp-sa.json
cfg="$(mktemp -d)"
trap 'rm -rf "$cfg"' EXIT
if [[ ! -s "$key" ]]; then
  echo "Missing $key; run: make azure-env-push" >&2
  exit 1
fi
systemctl stop jarvis.service || true
export CLOUDSDK_CONFIG="$cfg"
gcloud --quiet auth activate-service-account --key-file="$key"
gcloud --quiet storage cp "gs://${bucket}/${date}.db" /tmp/jarvis-restore.db --project="$project"
if [[ ! -s /tmp/jarvis-restore.db ]]; then
  echo "Download failed: gs://${bucket}/${date}.db" >&2
  systemctl start jarvis.service
  exit 1
fi
mv /mnt/data/jarvis.db "/mnt/data/jarvis.db.pre-restore-$(date +%s)" 2>/dev/null || true
rm -f /mnt/data/jarvis.db-wal /mnt/data/jarvis.db-shm
install -o root -g root -m 0644 /tmp/jarvis-restore.db /mnt/data/jarvis.db
rm -f /tmp/jarvis-restore.db
sqlite3 /mnt/data/jarvis.db 'PRAGMA integrity_check;'
systemctl start jarvis.service
REMOTE

# Wait for health on the restored DB.
DEADLINE=$((SECONDS + 300))
while (( SECONDS < DEADLINE )); do
  if azure_ssh 'curl -fsS -m 5 -o /dev/null http://127.0.0.1:8000/api/health'; then
    echo "Restore complete; app healthy. Previous DB kept as /mnt/data/jarvis.db.pre-restore-<ts>"
    exit 0
  fi
  sleep 2
done
echo "App did not become healthy after restore; inspect: make azure-logs" >&2
exit 1
