#!/usr/bin/env bash
# Fetch secrets for the staging environment and write /etc/jarvis-staging/.env.
# Runs at first boot AND before jarvis-staging.service restarts.
#
# Staging shares most values with production on purpose (same LLM key, same
# Google OAuth client, same push keys, same comment-attachment bucket) but
# MUST NOT share JWT_SECRET: production-issued tokens would otherwise be valid
# on staging and vice versa. We derive a distinct staging secret from the
# production secret via HMAC-SHA256 instead of adding a second Secret Manager
# secret version (keeps staging at $0).
#
# Secrets are read from the Secret Manager REST API with a single metadata-server
# token and one connection-reusing `curl` invocation, rather than one
# `gcloud secrets versions access` per secret (gcloud here is a snap whose cold
# start costs 1-60s per invocation).
set -euo pipefail

ENV_FILE=/etc/jarvis-staging/.env
TMP="$(mktemp)"
SECRET_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP" "$SECRET_DIR"' EXIT

# Every secret this script reads, in a stable order; the position is used for
# the per-secret fetch files.
names=(
  jarvis-jwt-secret
  jarvis-llm-api-key
  jarvis-llm-model
  jarvis-llm-planning-model
  jarvis-gcs-comments-bucket
  jarvis-google-oauth-client-id
  jarvis-google-oauth-client-secret
  jarvis-vapid-public-key
  jarvis-vapid-private-key
  jarvis-vapid-subject
  jarvis-smtp-host
  jarvis-smtp-port
  jarvis-smtp-username
  jarvis-smtp-password
  jarvis-smtp-from
  jarvis-smtp-starttls
  jarvis-smtp-ssl
)
declare -A secret_index=()
for i in "${!names[@]}"; do secret_index["${names[$i]}"]="$i"; done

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
  curl -sS --max-time 45 -H "Authorization: Bearer ${ACCESS_TOKEN}" \
    "${args[@]}" || true
fi

# Print the latest version of a secret. Returns non-zero when absent.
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

get() {
  secret_access "$1"
}

# Emit KEY=value for an optional secret. A missing secret, one with no enabled
# version, and one the VM service account cannot read are all silently skipped.
optional() {
  local key="$1" name="$2" value
  value="$(secret_access "$name" 2>/dev/null)" || return 0
  [[ -n "$value" ]] || return 0
  printf '%s=%s\n' "$key" "$value"
}

prod_jwt="$(get jarvis-jwt-secret)"
staging_jwt="$(printf '%s' "$prod_jwt" | openssl dgst -sha256 -hmac 'jarvis-staging' -hex | awk '{print $NF}')"

mkdir -p "$(dirname "$ENV_FILE")"

{
  printf 'JWT_SECRET=%s\n' "$staging_jwt"
  printf 'LLM_API_KEY=%s\n' "$(get jarvis-llm-api-key)"
  printf 'LLM_MODEL=%s\n' "$(get jarvis-llm-model)"
  printf 'LLM_PLANNING_MODEL=%s\n' "$(get jarvis-llm-planning-model)"
  printf 'GCS_COMMENTS_BUCKET=%s\n' "$(get jarvis-gcs-comments-bucket)"
  printf 'GOOGLE_OAUTH_CLIENT_ID=%s\n' "$(get jarvis-google-oauth-client-id)"
  printf 'GOOGLE_OAUTH_CLIENT_SECRET=%s\n' "$(get jarvis-google-oauth-client-secret)"
  printf 'GOOGLE_OAUTH_REDIRECT_URI=%s\n' "https://staging.jarvis-assist.help/auth/google/callback"
  printf 'VAPID_PUBLIC_KEY=%s\n' "$(get jarvis-vapid-public-key)"
  printf 'VAPID_PRIVATE_KEY=%s\n' "$(get jarvis-vapid-private-key)"
  printf 'VAPID_SUBJECT=%s\n' "$(get jarvis-vapid-subject)"
  optional SMTP_HOST jarvis-smtp-host
  optional SMTP_PORT jarvis-smtp-port
  optional SMTP_USERNAME jarvis-smtp-username
  optional SMTP_PASSWORD jarvis-smtp-password
  optional SMTP_FROM jarvis-smtp-from
  optional SMTP_STARTTLS jarvis-smtp-starttls
  optional SMTP_SSL jarvis-smtp-ssl
} > "$TMP"

install -m 0600 "$TMP" "$ENV_FILE"
echo "Wrote $ENV_FILE ($(wc -l < "$ENV_FILE") entries)"
