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
  "TELEGRAM_BOT_TOKEN:jarvis-telegram-bot-token"
  "TELEGRAM_BOT_USERNAME:jarvis-telegram-bot-username"
  "TELEGRAM_WEBHOOK_SECRET:jarvis-telegram-webhook-secret"
  "GCS_COMMENTS_BUCKET:jarvis-gcs-comments-bucket"
  "GOOGLE_OAUTH_CLIENT_ID:jarvis-google-oauth-client-id"
  "GOOGLE_OAUTH_CLIENT_SECRET:jarvis-google-oauth-client-secret"
  "GOOGLE_OAUTH_REDIRECT_URI:jarvis-google-oauth-redirect-uri"
  "VAPID_PUBLIC_KEY:jarvis-vapid-public-key"
  "VAPID_PRIVATE_KEY:jarvis-vapid-private-key"
  "VAPID_SUBJECT:jarvis-vapid-subject"
)

mkdir -p "$(dirname "$ENV_FILE")"

{
  for entry in "${SECRETS[@]}"; do
    key="${entry%%:*}"
    name="${entry##*:}"
    value="$(gcloud secrets versions access latest --secret="$name")"
    printf '%s=%s\n' "$key" "$value"
  done
} > "$TMP"

install -m 0600 "$TMP" "$ENV_FILE"
echo "Wrote $ENV_FILE ($(wc -l < "$ENV_FILE") entries)"
