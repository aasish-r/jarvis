#!/usr/bin/env bash
# Daily production SQLite backup for the Azure VM.
#
# Target comes from /etc/jarvis/backup.env (rendered by Terraform from
# deploy/azure/vm/cloud-init.yaml):
#
#   gcs   (default) → gs://$GCS_BACKUP_BUCKET/YYYY-MM-DD.db — the same object
#         naming the GCP VM used, so `make db-pull` and `make db-restore` keep
#         working after cutover. Retention is the bucket's existing 14-day
#         lifecycle; auth uses /etc/jarvis/gcp-sa.json (the key comment
#         attachments already need).
#
#   azure → daily/YYYY-MM-DD.db plus weekly/YYYY-Www.db in the private Blob
#         container, uploaded with the VM's system-assigned managed identity
#         (`az login --identity`, no key on disk), pruned to 14 daily + 6 weekly.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/jarvis/backup.env

DB_PATH="${DB_PATH:-/mnt/data/jarvis.db}"
CONTAINER="${AZURE_BACKUP_CONTAINER:-backups}"
STAMP="$(date -u +%Y-%m-%d)"

if [[ ! -f "$DB_PATH" ]]; then
  echo "No database at $DB_PATH yet; skipping backup."
  exit 0
fi

TMP="$(mktemp --suffix=.db)"
cleanup() {
  rm -f "$TMP"
  if [[ -n "${CLOUDSDK_CONFIG:-}" && "${CLOUDSDK_CONFIG}" == /tmp/* ]]; then
    rm -rf -- "$CLOUDSDK_CONFIG"
  fi
}
trap cleanup EXIT

# SQLite's .backup API makes a consistent snapshot even if the app is writing.
sqlite3 "$DB_PATH" ".backup $TMP"

backup_gcs() {
  local key=/etc/jarvis/gcp-sa.json project_args=()
  if [[ ! -s "$key" ]]; then
    echo "Missing $key; cannot back up to GCS. Run: make azure-env-push" >&2
    exit 1
  fi
  [[ -n "${GCP_PROJECT:-}" ]] && project_args=(--project="${GCP_PROJECT}")
  # gcloud resolves its identity from its own config, not from ADC env vars, so
  # activate the key into a throwaway config dir. Nothing persists on the VM.
  CLOUDSDK_CONFIG="$(mktemp -d)"
  export CLOUDSDK_CONFIG
  gcloud --quiet auth activate-service-account --key-file="$key"
  gcloud --quiet storage cp "$TMP" "gs://${GCS_BACKUP_BUCKET}/${STAMP}.db" "${project_args[@]}"
  echo "Backed up ${DB_PATH} -> gs://${GCS_BACKUP_BUCKET}/${STAMP}.db"
}

prune_prefix() {
  local prefix="$1" keep="$2" names=() n name
  mapfile -t names < <(
    az storage blob list \
      --account-name "$AZURE_STORAGE_ACCOUNT" \
      --container-name "$CONTAINER" \
      --prefix "$prefix" \
      --query "[].name" --output tsv \
      --auth-mode login --only-show-errors 2>/dev/null | sort
  )
  n="${#names[@]}"
  (( n > keep )) || return 0
  for name in "${names[@]:0:n-keep}"; do
    echo "pruning $name"
    az storage blob delete \
      --account-name "$AZURE_STORAGE_ACCOUNT" \
      --container-name "$CONTAINER" \
      --name "$name" \
      --auth-mode login --only-show-errors >/dev/null 2>&1 || true
  done
}

backup_azure() {
  if [[ -z "${AZURE_STORAGE_ACCOUNT:-}" ]]; then
    echo "AZURE_STORAGE_ACCOUNT is not set in /etc/jarvis/backup.env" >&2
    exit 1
  fi
  az login --identity --output none
  az storage blob upload \
    --account-name "$AZURE_STORAGE_ACCOUNT" \
    --container-name "$CONTAINER" \
    --name "daily/${STAMP}.db" \
    --file "$TMP" \
    --overwrite \
    --auth-mode login --only-show-errors
  echo "Backed up ${DB_PATH} -> blob ${CONTAINER}/daily/${STAMP}.db"

  if [[ "$(date -u +%u)" == "7" ]]; then
    az storage blob upload \
      --account-name "$AZURE_STORAGE_ACCOUNT" \
      --container-name "$CONTAINER" \
      --name "weekly/$(date -u +%G-W%V).db" \
      --file "$TMP" \
      --overwrite \
      --auth-mode login --only-show-errors
    echo "Wrote weekly blob weekly/$(date -u +%G-W%V).db"
  fi

  prune_prefix daily/ 14
  prune_prefix weekly/ 6
}

case "${BACKUP_TARGET:-gcs}" in
  gcs) backup_gcs ;;
  azure) backup_azure ;;
  *)
    echo "Unknown BACKUP_TARGET='${BACKUP_TARGET}' in /etc/jarvis/backup.env (expected gcs or azure)" >&2
    exit 2
    ;;
esac
