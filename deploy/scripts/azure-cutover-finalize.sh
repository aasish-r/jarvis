#!/usr/bin/env bash
# Finalize the cutover: hand production over to the Azure VM for good.
#
# This is deliberately the only script that makes production unreachable on GCP,
# and it refuses to run unless the Azure side is already serving the domain
# correctly. It does NOT touch staging:
#   - staging runs as a second container on the same GCP VM (jarvis-staging);
#     both units stay enabled and serving staging.jarvis-assist.help
#   - only the production units (jarvis.service, jarvis-backup.timer,
#     duckdns-update.timer) are disabled
#   - the GCP data disk is left intact as the rollback snapshot
#
# Then it flips the repository variable PROD_DEPLOY_TARGET to azure, so the next
# release tag deploys production to the Azure VM instead of GCP.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

DOMAIN=jarvis-assist.help
AZURE_IP="$(azure_tf_output public_ip)"

echo "==> Preflight: Azure must be serving ${DOMAIN} over HTTPS"
resolved="$(dig +short "$DOMAIN" A @1.1.1.1 2>/dev/null | tr '\n' ' ')"
if [[ "$resolved" != "$AZURE_IP " ]]; then
  echo "DNS for ${DOMAIN} is '${resolved}', not ${AZURE_IP}. Run make azure-cutover-verify first." >&2
  exit 1
fi
curl -fsS --max-time 10 "https://${DOMAIN}/api/health" >/dev/null || {
  echo "https://${DOMAIN}/api/health is not healthy; refusing to finalize." >&2
  exit 1
}

echo "==> Preflight: GCP staging must still be running (it must not be affected)"
STAGING_STATE="$(gcp_ssh 'systemctl is-active jarvis-staging.service' | tail -n 1 || true)"
if [[ "$STAGING_STATE" != "active" ]]; then
  echo "GCP jarvis-staging.service is '${STAGING_STATE}' before any change. Fix staging first." >&2
  exit 1
fi
echo "    staging: ${STAGING_STATE}"

confirm "Disable GCP production units (jarvis.service, jarvis-backup.timer, duckdns-update.timer), leaving staging alone?" || {
  echo "Aborted; nothing changed."; exit 1
}

echo "==> Disabling GCP production units"
gcp_ssh 'sudo systemctl disable --now jarvis.service jarvis-backup.timer'
echo "    jarvis.service + jarvis-backup.timer disabled"
gcp_ssh 'sudo systemctl disable --now duckdns-update.timer 2>/dev/null || true'
echo "    duckdns-update.timer disabled"
if [[ "$(gcp_ssh 'systemctl is-active jarvis.service' | tail -n 1 || true)" == "active" ]]; then
  echo "!! GCP jarvis.service is still active; investigate before removing the GCP fallback." >&2
  exit 1
fi
if [[ "$(gcp_ssh 'systemctl is-active jarvis-staging.service' | tail -n 1 || true)" != "active" ]]; then
  echo "!! GCP staging is no longer active after disabling production — re-enable it!" >&2
  exit 1
fi
echo "    staging still active: yes"

echo "==> Flipping the production deploy target to Azure"
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  gh variable set PROD_DEPLOY_TARGET --body azure
  echo "    gh variable PROD_DEPLOY_TARGET=azure"
else
  echo "!! gh CLI not authenticated. Set it by hand: gh variable set PROD_DEPLOY_TARGET --body azure" >&2
fi

echo "==> Final health check"
if curl -fsS --max-time 10 "https://${DOMAIN}/api/health" >/dev/null; then
  echo "    https://${DOMAIN}/api/health OK"
else
  echo "!! production health check failed after finalize — roll back with deploy/scripts/azure-rollback.sh" >&2
  exit 1
fi

cat <<EOF

==> Cutover finalized.

Production:    Azure VM ${AZURE_IP} (https://${DOMAIN})
Staging:       unchanged on the GCP VM (https://staging.${DOMAIN})
GCP prod:      stopped + disabled; its data disk and the last GCS backup are the
                rollback snapshot
Deploy target: PROD_DEPLOY_TARGET=azure (next v* tag deploys to Azure)

Prove the CI path once by re-running the production deploy for the current tag:
  gh workflow run deploy-prod.yml --ref <the-release-tag-you-deployed>

Rollback: deploy/scripts/azure-rollback.sh (flip DNS + variable back, re-enable
GCP units; add --with-db to copy the Azure database back to GCP).
EOF
