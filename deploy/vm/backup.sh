#!/usr/bin/env bash
# Back up /mnt/data/jarvis.db to GCS using sqlite3 .backup for a consistent snapshot.
set -euo pipefail

DB=/mnt/data/jarvis.db
BUCKET="$(cat /etc/jarvis/backup_bucket)"
STAMP="$(date -u +%Y-%m-%d)"
TMP="$(mktemp --suffix=.db)"

trap 'rm -f "$TMP"' EXIT

if [[ ! -f "$DB" ]]; then
  echo "No database at $DB yet; skipping backup."
  exit 0
fi

sqlite3 "$DB" ".backup $TMP"
gcloud storage cp "$TMP" "gs://${BUCKET}/${STAMP}.db"
echo "Backed up ${DB} -> gs://${BUCKET}/${STAMP}.db"
