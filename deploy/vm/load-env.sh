#!/usr/bin/env bash
# Fetch secrets from Secret Manager and write /etc/jarvis/.env.
# Runs at first boot AND before jarvis.service restarts (so rotation takes effect).
#
# Secrets are read from the Secret Manager REST API with a single metadata-server
# token rather than one `gcloud secrets versions access` per secret: gcloud on
# this VM is a snap whose cold start costs 1-60s per invocation, and there are
# ~13 secrets, so the old path added 10-60s to every service restart. All
# payloads are fetched by one `curl` invocation so the TLS connection is reused.
set -euo pipefail

ENV_FILE=/etc/jarvis/.env
TMP="$(mktemp)"
SECRET_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP" "$SECRET_DIR"' EXIT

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

# Password-reset email (SMTP) is optional: a fresh deploy must keep working
# before the operator creates these secrets (the app then logs a warning and
# sends no mail). Only write a key when its secret exists; absent secrets are
# silently skipped rather than failing the env write.
OPTIONAL_SECRETS=(
  "SMTP_HOST:jarvis-smtp-host"
  "SMTP_PORT:jarvis-smtp-port"
  "SMTP_USERNAME:jarvis-smtp-username"
  "SMTP_PASSWORD:jarvis-smtp-password"
  "SMTP_FROM:jarvis-smtp-from"
  "SMTP_STARTTLS:jarvis-smtp-starttls"
  "SMTP_SSL:jarvis-smtp-ssl"
)

# Every secret, in a stable order, with its position used for the fetch files.
names=()
declare -A secret_index=()
for entry in "${SECRETS[@]}" "${OPTIONAL_SECRETS[@]}"; do
  name="${entry##*:}"
  secret_index["$name"]="${#names[@]}"
  names+=("$name")
done

metadata() {
  curl -fsS --max-time 5 -H 'Metadata-Flavor: Google' \
    "http://metadata.google.internal/computeMetadata/v1/$1"
}

metadata_available=0
PROJECT_ID=""
ACCESS_TOKEN=""
if command -v curl >/dev/null && command -v jq >/dev/null; then
  PROJECT_ID="$(metadata project/project-id 2>/dev/null || true)"
  ACCESS_TOKEN="$(metadata instance/service-accounts/default/token 2>/dev/null \
    | jq -r '.access_token // empty' || true)"
  if [[ -n "$PROJECT_ID" && -n "$ACCESS_TOKEN" ]]; then
    metadata_available=1
  fi
fi

if [[ "$metadata_available" -eq 1 ]]; then
  api="https://secretmanager.googleapis.com/v1/projects/${PROJECT_ID}/secrets"
  args=()
  for name in "${names[@]}"; do
    args+=(-o "$SECRET_DIR/${secret_index[$name]}.json"
           --url "${api}/${name}/versions/latest:access")
  done
  # One invocation: curl keeps the TLS connection alive across URLs. Errors are
  # recorded per file (no --fail) so each secret is validated below. The
  # deadline covers a cold VM where the connection is not reused (~1.3s/secret).
  curl -sS --max-time 45 -H "Authorization: Bearer ${ACCESS_TOKEN}" \
    "${args[@]}" || true
fi

# Print the latest version of a secret. Returns non-zero when the secret is
# absent (optional secrets are allowed to be missing).
#
# This probes with `versions:access`, never `secrets get`/`secrets describe`:
# the VM service account holds roles/secretmanager.secretAccessor, which can
# read versions but cannot get the secret itself, so a describe probe would
# hide every optional value.
secret_access() {
  local name="$1" file
  if [[ "$metadata_available" -eq 1 ]]; then
    file="$SECRET_DIR/${secret_index[$name]}.json"
    [[ -s "$file" ]] || return 1
    jq -r '.payload.data // empty' "$file" | base64 -d 2>/dev/null
  else
    # No metadata server (script run outside the VM): fall back to gcloud.
    gcloud secrets versions access latest --secret="$name"
  fi
}

# Emit KEY=value for an optional secret. A missing secret, one with no enabled
# version, and one the VM service account cannot read are all silently skipped.
optional() {
  local key="$1" name="$2" value
  value="$(secret_access "$name" 2>/dev/null)" || return 0
  [[ -n "$value" ]] || return 0
  printf '%s=%s\n' "$key" "$value"
}

mkdir -p "$(dirname "$ENV_FILE")"

{
  for entry in "${SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(secret_access "$name")"
    printf '%s=%s\n' "$key" "$value"
  done
  for entry in "${OPTIONAL_SECRETS[@]}"; do
    optional "${entry%%:*}" "${entry##*:}"
  done
} > "$TMP"

install -m 0600 "$TMP" "$ENV_FILE"
echo "Wrote $ENV_FILE ($(wc -l < "$ENV_FILE") entries)"
