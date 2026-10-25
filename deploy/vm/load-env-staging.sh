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
set -euo pipefail

ENV_FILE=/etc/jarvis-staging/.env
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

get() {
  gcloud secrets versions access latest --secret="$1"
}

# Password-reset email (SMTP) is optional. Staging shares the production SMTP
# credentials so reset mail can be exercised before release; when the operator
# has not created the secrets yet, the keys are omitted and the app logs a
# warning instead of sending. Never fail the env write on a missing secret.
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
