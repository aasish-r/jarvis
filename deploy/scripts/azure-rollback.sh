#!/usr/bin/env bash
# Roll production back from the Azure VM to the GCP VM.
#
# The GCP prod units were only disabled, never removed: the GCP data disk still
# holds the pre-cutover database (+ the 14-day GCS backup history), so rollback is
# mostly DNS + re-enable. This script:
#
#   1. flips PROD_DEPLOY_TARGET back to gcp
#   2. optionally copies the Azure database back to GCP (--with-db) so any
#      messages/entries written while Azure was live are preserved
#   3. walks you through the GoDaddy DNS flip (@ and www -> GCP static IP) and
#      waits for propagation
#   4. re-enables + starts the GCP production units (staging is untouched)
#   5. parks the Azure VM (stops units, disables timers) so it cannot fight DNS
#   6. verifies https://jarvis-assist.help is served from GCP again
#
# Usage:
#   deploy/scripts/azure-rollback.sh            # DNS + units, keep GCP DB as-is
#   deploy/scripts/azure-rollback.sh --with-db  # also copy Azure DB -> GCP
#
# The Azure VM keeps running (cheap only if you stop it): after a successful
# rollback either keep it as a warm standby or tear it down in the Azure portal
# / with terraform destroy (the data disk has prevent_destroy — remove that first
# if you really want the disk deleted).
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

DOMAIN=jarvis-assist.help
WITH_DB=0
WAIT_SECONDS="${WAIT_SECONDS:-3600}"
for arg in "$@"; do
  case "$arg" in
    --with-db) WITH_DB=1 ;;
    --no-wait-dns) WAIT_SECONDS=0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

GCP_IP="$(gcp_public_ip)"
AZURE_IP="$(azure_tf_output public_ip)"
echo "Rollback plan:"
echo "  production moves back to GCP VM $(gcp_vm_name) (${GCP_IP})"
echo "  DNS @/www: ${AZURE_IP} -> ${GCP_IP}"
echo "  PROD_DEPLOY_TARGET -> gcp; GCP prod units re-enabled; Azure units parked"
echo "  database: $( [[ "$WITH_DB" == 1 ]] && echo "copy the current Azure DB back to GCP (--with-db)" || echo "GCP data disk as-is (pre-cutover DB)" )"
echo
confirm "Roll production back to GCP?" || { echo "Aborted."; exit 1; }

echo "==> [1/6] Flipping PROD_DEPLOY_TARGET back to gcp"
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  gh variable set PROD_DEPLOY_TARGET --body gcp
  echo "    PROD_DEPLOY_TARGET=gcp"
else
  echo "!! gh not authenticated — set it manually: gh variable set PROD_DEPLOY_TARGET --body gcp" >&2
fi

if [[ "$WITH_DB" == "1" ]]; then
  echo "==> [2/6] Copying the Azure database back to GCP"
  echo "    Stopping both containers for a consistent copy..."
  azure_ssh 'sudo systemctl stop jarvis.service'
  gcp_ssh 'sudo systemctl stop jarvis.service 2>/dev/null || true'
  tmpdir="$(mktemp -d)"
  trap 'rm -rf "$tmpdir"' EXIT
  azure_ssh 'sudo sqlite3 /mnt/data/jarvis.db ".backup /tmp/jarvis-rollback.db" && sudo chmod 0644 /tmp/jarvis-rollback.db'
  require_azure_ssh_key
  scp "${AZURE_SSH_OPTS[@]}" "$AZURE_VM_USER@$AZURE_VM_HOST:/tmp/jarvis-rollback.db" "$tmpdir/jarvis.db"
  azure_ssh 'sudo rm -f /tmp/jarvis-rollback.db'
  if command -v sqlite3 >/dev/null 2>&1; then
    [[ "$(sqlite3 "$tmpdir/jarvis.db" 'PRAGMA integrity_check;')" == "ok" ]] || {
      echo "Azure DB copy failed integrity_check; aborting (GCP DB untouched)." >&2
      gcp_ssh 'sudo systemctl start jarvis.service'
      exit 1
    }
  fi
  # Upload to the GCP VM via its IAP tunnel, then swap in place.
  gcloud compute scp "$tmpdir/jarvis.db" "$(gcp_vm_name):/tmp/jarvis-rollback.db" \
    --zone="$(gcp_vm_zone)" --tunnel-through-iap --quiet
  gcp_ssh "sudo install -o root -g root -m 0644 /tmp/jarvis-rollback.db /mnt/data/jarvis.db && sudo rm -f /tmp/jarvis-rollback.db /mnt/data/jarvis.db-wal /mnt/data/jarvis.db-shm && sudo sqlite3 /mnt/data/jarvis.db 'PRAGMA integrity_check;'"
  echo "    database copied back"
else
  echo "==> [2/6] Keeping the GCP data disk database (pre-cutover snapshot)"
fi

echo "==> [3/6] Change the GoDaddy DNS records now:"
echo "      @    A  ${AZURE_IP}  ->  ${GCP_IP}"
echo "      www  A  ${AZURE_IP}  ->  ${GCP_IP}"
echo "      (keep staging.${DOMAIN} at ${GCP_IP} — it never changed)"
if ! confirm "DNS records changed at GoDaddy?"; then
  echo "Aborted before touching GCP/Azure units. Re-run when DNS is updated." >&2
  exit 1
fi

echo "==> [4/6] Waiting for DNS to resolve to the GCP VM"
if (( WAIT_SECONDS > 0 )); then
  azure_wait_for_dns "$DOMAIN" "$GCP_IP" "$WAIT_SECONDS"
  azure_wait_for_dns "www.${DOMAIN}" "$GCP_IP" "$WAIT_SECONDS"
else
  echo "    skipped (--no-wait-dns)"
fi

echo "==> [5/6] Re-enabling GCP production units (staging untouched)"
gcp_ssh 'sudo systemctl enable --now jarvis.service jarvis-backup.timer duckdns-update.timer'
# If a previous deploy pinned a newer image than the one GCP had, promote it via
# the production workflow now that PROD_DEPLOY_TARGET=gcp (printed below).

echo "==> [6/6] Parking the Azure production stack"
azure_ssh 'sudo systemctl stop caddy.service jarvis.service 2>/dev/null || true
  sudo systemctl disable --now duckdns-update.timer jarvis-backup.timer jarvis-watchdog.timer 2>/dev/null || true
  sudo touch /etc/jarvis/watchdog.disabled'

echo "==> Verifying GCP is serving https://${DOMAIN}"
if azure_wait_for_https "https://$DOMAIN" 300; then
  echo "    GCP production healthy"
else
  echo "!! GCP did not answer healthy yet. Check: make staging-ssh CMD='sudo journalctl -u jarvis -n 100 --no-pager'" >&2
  exit 1
fi

cat <<EOF

==> Rollback complete — production is back on the GCP VM (${GCP_IP}).

Still to do:
  1. Bring GCP to the same image the Azure VM was running (tag deploys now target
     GCP again):  gh workflow run deploy-prod.yml --ref <the-release-tag>
     or from a checkout:  make deploy-tag TAG=<sha>  (GCP path)
  2. Decide what to do with the Azure VM: stop it in the portal to stop the
     static IPv4 charge, or keep it as a warm standby for the next cutover.
  3. The Azure database copy you may have just taken back is the source of truth
     for anything written while Azure was live; the pre-cutover GCS backups are
     still in gs://$(azure_tf_output gcs_backup_bucket)/ if you need older data.
EOF
