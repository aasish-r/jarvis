#!/usr/bin/env bash
# ExecStartPre for jarvis.service on the Azure VM.
#
# The GCP VM builds /etc/jarvis/.env at every restart by talking to Secret
# Manager with its metadata-server identity. The Azure VM has no GCP identity, so
# that pattern cannot be copied: /etc/jarvis/.env is rendered on the operator's
# laptop by `make azure-env-push` (from GCP Secret Manager, using the existing
# developer auth) and streamed over SSH with the GCP runtime key.
#
# This script therefore fetches nothing. It only makes the failure explicit:
# systemd refuses to start the container when the env file or key is missing,
# instead of booting an app with empty secrets.
set -euo pipefail

ENV_FILE=/etc/jarvis/.env
GCP_KEY=/etc/jarvis/gcp-sa.json
missing=0

if [[ ! -s "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE — run: make azure-env-push" >&2
  missing=1
else
  for required in JWT_SECRET LLM_API_KEY LLM_MODEL; do
    if ! grep -q "^${required}=" "$ENV_FILE"; then
      echo "Missing ${required} in $ENV_FILE — re-run: make azure-env-push" >&2
      missing=1
    fi
  done
fi

if [[ ! -s "$GCP_KEY" ]]; then
  echo "Missing $GCP_KEY (GCP runtime service-account key for comment attachments and GCS backups) — run: make azure-env-push" >&2
  missing=1
fi

# docker compose reads these files but never fixes their mode; keep secrets
# root-only even if a previous push or a restore got the mode wrong.
chmod 0600 "$ENV_FILE" 2>/dev/null || true
chmod 0600 "$GCP_KEY" 2>/dev/null || true

exit "$missing"
