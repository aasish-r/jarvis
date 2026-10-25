#!/usr/bin/env bash
# Fetch secrets from Secret Manager and write /etc/jarvis/.env.
# Runs at first boot AND before jarvis.service restarts (so rotation takes effect).
set -euo pipefail

ENV_FILE=/etc/jarvis/.env
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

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

# Emit KEY=value for an optional secret. A missing secret, one with no
# enabled version, and one the VM service account cannot read are all silently
# skipped. Probe with `versions access`, never `secrets describe`: the VM role
# is secretAccessor, which can read versions but cannot get the secret itself,
# so a describe probe would hide every optional value.
optional() {
  local key="$1" name="$2" value
  value="$(gcloud secrets versions access latest --secret="$name" 2>/dev/null)" || return 0
  [ -n "$value" ] || return 0
  printf '%s=%s\n' "$key" "$value"
}

mkdir -p "$(dirname "$ENV_FILE")"

{
  for entry in "${SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(gcloud secrets versions access latest --secret="$name")"
    printf '%s=%s\n' "$key" "$value"
  done
  for entry in "${OPTIONAL_SECRETS[@]}"; do
    optional "${entry%%:*}" "${entry##*:}"
  done
} > "$TMP"

install -m 0600 "$TMP" "$ENV_FILE"
echo "Wrote $ENV_FILE ($(wc -l < "$ENV_FILE") entries)"
