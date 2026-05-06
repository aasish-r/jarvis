#!/usr/bin/env bash
# Restore a specific backup from GCS into /mnt/data/jarvis.db on the VM.
# Usage: DATE=YYYY-MM-DD deploy/scripts/db-restore.sh
set -euo pipefail

: "${DATE:?Set DATE=YYYY-MM-DD}"

cd "$(git rev-parse --show-toplevel)/deploy/terraform"
BUCKET="$(terraform output -raw backup_bucket)"
VM="$(terraform output -raw vm_name)"
ZONE="$(terraform output -raw vm_zone)"

read -rp "Restore gs://${BUCKET}/${DATE}.db onto ${VM}? This OVERWRITES the current DB. [y/N] " yn
[[ "$yn" == "y" ]] || { echo "Aborted."; exit 1; }

gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap --command="
  set -e
  sudo systemctl stop jarvis.service
  sudo gcloud storage cp gs://${BUCKET}/${DATE}.db /tmp/restore.db
  sudo mv /mnt/data/jarvis.db /mnt/data/jarvis.db.pre-restore-\$(date +%s) || true
  sudo mv /tmp/restore.db /mnt/data/jarvis.db
  sudo chown root:root /mnt/data/jarvis.db
  sudo systemctl start jarvis.service
"
echo "Restore complete. Previous DB saved as /mnt/data/jarvis.db.pre-restore-<ts>"
