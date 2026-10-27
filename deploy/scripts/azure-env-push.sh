#!/usr/bin/env bash
# Render /etc/jarvis/.env for the Azure production VM and push it (plus the GCP
# runtime service-account key) over SSH.
#
# Source of truth stays GCP Secret Manager: the operands are the same secret
# names deploy/vm/load-env.sh reads, pulled here with the operator's existing
# gcloud auth. Secrets are never stored in GitHub, in the repo, or on disk longer
# than this command runs.
#
# The GCP runtime key is what makes two GCP-backed features work on Azure:
#   - comment attachments in GCS (the app needs ADC; Azure has no GCP metadata),
#   - the default GCS backup target.
# See docs/runbook/production-azure.md for the one-time key creation.
#
# Usage:
#   make azure-env-push
#   GCP_SA_KEY_PATH=/path/to/key.json deploy/scripts/azure-env-push.sh
#
# This script writes files only; restart the app afterwards:
#   make azure-env-push && make azure-restart
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

GCP_SA_KEY_PATH="${GCP_SA_KEY_PATH:-$REPO_ROOT/deploy/azure/.secrets/gcp-runtime-sa.json}"

# GCP project that owns the secrets. Falls back to the active gcloud project.
GCP_PROJECT="${GCP_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --key) GCP_SA_KEY_PATH="$2"; shift 2 ;;
    --key=*) GCP_SA_KEY_PATH="${1#*=}"; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

require_gcloud
command -v jq >/dev/null 2>&1 || { echo "jq is required" >&2; exit 1; }

if [[ ! -s "$GCP_SA_KEY_PATH" ]]; then
  cat >&2 <<EOF
Missing GCP runtime service-account key at: ${GCP_SA_KEY_PATH}

Create it once (also documented in docs/runbook/production-azure.md):

  gcloud iam service-accounts create jarvis-azure-runtime \\
    --display-name="Jarvis Azure VM runtime (production)"
  SA=jarvis-azure-runtime@\${GCP_PROJECT:-<project>}.iam.gserviceaccount.com
  gcloud storage buckets add-iam-policy-binding gs://\${GCS_COMMENTS_BUCKET} \\
    --member="serviceAccount:\$SA" --role=roles/storage.objectAdmin
  gcloud storage buckets add-iam-policy-binding gs://\${GCS_BACKUP_BUCKET} \\
    --member="serviceAccount:\$SA" --role=roles/storage.objectUser
  mkdir -p deploy/azure/.secrets && chmod 700 deploy/azure/.secrets
  gcloud iam service-accounts keys create deploy/azure/.secrets/gcp-runtime-sa.json \\
    --iam-account="\$SA"
  chmod 600 deploy/azure/.secrets/gcp-runtime-sa.json

Or point GCP_SA_KEY_PATH at an existing key file.
EOF
  exit 1
fi

# Same names deploy/vm/load-env.sh reads. Keep the two lists in sync.
SECRETS=(
  "JWT_SECRET:jarvis-jwt-secret"
  "LLM_API_KEY:jarvis-llm-api-key"
  "LLM_MODEL:jarvis-llm-model"
  "LLM_PLANNING_MODEL:jarvis-llm-planning-model"
  "DUCKDNS_TOKEN:jarvis-duckdns-token"
  "DUCKDNS_SUBDOMAIN:jarvis-duckdns-subdomain"
  "GCS_COMMENTS_BUCKET:jarvis-gcs-comments-bucket"
  "GOOGLE_OAUTH_CLIENT_ID:jarvis-google-oauth-client-id"
  "GOOGLE_OAUTH_CLIENT_SECRET:jarvis-google-oauth-client-secret"
  "GOOGLE_OAUTH_REDIRECT_URI:jarvis-google-oauth-redirect-uri"
  "VAPID_PUBLIC_KEY:jarvis-vapid-public-key"
  "VAPID_PRIVATE_KEY:jarvis-vapid-private-key"
  "VAPID_SUBJECT:jarvis-vapid-subject"
)
OPTIONAL_SECRETS=(
  "SMTP_HOST:jarvis-smtp-host"
  "SMTP_PORT:jarvis-smtp-port"
  "SMTP_USERNAME:jarvis-smtp-username"
  "SMTP_PASSWORD:jarvis-smtp-password"
  "SMTP_FROM:jarvis-smtp-from"
  "SMTP_STARTTLS:jarvis-smtp-starttls"
  "SMTP_SSL:jarvis-smtp-ssl"
)

gcloud_project_args=()
[[ -n "$GCP_PROJECT" ]] && gcloud_project_args=(--project="$GCP_PROJECT")

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
umask 077
envfile="$tmpdir/.env"

fetch_secret() {
  local name="$1"
  gcloud secrets versions access latest --secret="$name" "${gcloud_project_args[@]}" 2>/dev/null
}

{
  echo "# Rendered $(date -u +%FT%TZ) from GCP Secret Manager by deploy/scripts/azure-env-push.sh."
  echo "# Do not edit on the VM: re-run 'make azure-env-push' (then 'make azure-restart')."
  echo "# GOOGLE_APPLICATION_CREDENTIALS is set by the Azure compose file."
  for entry in "${SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(fetch_secret "$name")" || {
      echo "Failed to read secret ${name} (project: ${GCP_PROJECT:-default})." >&2
      exit 1
    }
    if [[ "$value" == *$'\n'* ]]; then
      echo "Secret ${name} contains a newline; .env rendering aborted." >&2
      exit 1
    fi
    printf '%s=%s\n' "$key" "$value"
  done
  for entry in "${OPTIONAL_SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(fetch_secret "$name" || true)"
    [[ -n "$value" ]] || continue
    printf '%s=%s\n' "$key" "$value"
  done
  printf 'GOOGLE_APPLICATION_CREDENTIALS=/etc/jarvis/gcp-sa.json\n'
} > "$envfile"
chmod 0600 "$envfile"

entries="$(grep -cE '^[A-Z_]+=' "$envfile" || true)"
echo "==> Rendered ${entries} env entries from GCP Secret Manager (project: ${GCP_PROJECT:-default})"

echo "==> Pushing env + GCP runtime key to ${AZURE_VM_HOST}"
suffix="$(date -u +%Y%m%dT%H%M%S)-$$"
azure_scp_to "$envfile" "/tmp/jarvis.env.${suffix}"
azure_scp_to "$GCP_SA_KEY_PATH" "/tmp/jarvis-gcp-sa.${suffix}"

azure_ssh "set -e
  sudo install -o root -g root -m 0600 /tmp/jarvis.env.${suffix} /etc/jarvis/.env
  sudo install -o root -g root -m 0600 /tmp/jarvis-gcp-sa.${suffix} /etc/jarvis/gcp-sa.json
  rm -f /tmp/jarvis.env.${suffix} /tmp/jarvis-gcp-sa.${suffix}
  echo \"installed /etc/jarvis/.env (\$(sudo grep -cE '^[A-Z_]+=' /etc/jarvis/.env) entries, mode \$(sudo stat -c %a /etc/jarvis/.env))\"
  echo 'GCP runtime key installed at /etc/jarvis/gcp-sa.json'"

echo
echo "Env pushed. Restart the app to pick it up: make azure-restart"
echo "(or 'make azure-deploy' if a new image should land at the same time)."
