#!/usr/bin/env bash
# One-time production database migration: GCP VM → Azure VM.
#
# This is the step that takes production writes down briefly. It is deliberately
# interactive and refuses to start unless both VMs are healthy and the Azure app
# is already deployed.
#
# What it does, in order:
#   1. fresh GCS backup on the GCP VM (so pre-migration state exists even if the
#      local copy is lost)
#   2. stops the GCP production container (brief write pause — the app is down
#      from here until the DNS cutover completes or you run rollback)
#   3. sqlite3 .backup on the GCP data disk, scp to this machine, verify checksum
#      and integrity locally
#   4. stops the Azure container, installs the DB at /mnt/data/jarvis.db,
#      removes stale -wal/-shm, starts the app and waits for local health
#   5. verifies the DB checksum/integrity on Azure, runs the Azure backup once,
#      and keeps a local copy at data/azure-cutover/ for extra safety
#
# The GCP container is LEFT STOPPED on success (no split-brain: two databases
# receiving writes would diverge and the Azure copy would be stale before the DNS
# switch). This also makes rollback simple — see the printed next steps.
#
# Options:
#   KEEP_GCP_RUNNING=1  restart GCP production after a successful copy. Only for a
#                       dry run; the databases then diverge until cutover.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

KEEP_GCP_RUNNING="${KEEP_GCP_RUNNING:-0}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
GCP_STOPPED=0
COMPLETE=0

on_error() {
  local rc=$?
  echo
  echo "!! Migration failed (rc=${rc})." >&2
  if (( GCP_STOPPED == 1 && COMPLETE == 0 )); then
    echo "!! Restarting GCP production so the app is not left down..." >&2
    gcp_ssh 'sudo systemctl start jarvis.service' >/dev/null 2>&1 || true
    echo "!! GCP production restart requested — verify: curl -fsS https://jarvis-assist.help/api/health" >&2
  fi
  exit "$rc"
}
trap on_error ERR

wait_for_azure_health() {
  local deadline=$((SECONDS + 300)) attempt=0
  while (( SECONDS < deadline )); do
    attempt=$((attempt + 1))
    if azure_ssh 'curl -fsS -m 5 -o /dev/null http://127.0.0.1:8000/api/health' 2>/dev/null; then
      echo "   Azure app healthy after ${attempt} attempt(s)."
      return 0
    fi
    sleep 2
  done
  return 1
}

echo "==> Preflight"
require_gcloud
azure_wait_for_ssh 120
command -v sqlite3 >/dev/null 2>&1 || { echo "sqlite3 is required locally for the integrity check" >&2; exit 1; }

azure_ssh 'sudo test -s /etc/jarvis/.env && sudo test -s /etc/jarvis/image.env' || {
  echo "Azure VM is not ready: push secrets and deploy an image first." >&2
  echo "  make azure-bootstrap && make azure-env-push && make azure-deploy" >&2
  exit 1
}
GCP_IP="$(gcp_public_ip || true)"
GCP_ACTIVE="$(gcp_ssh 'systemctl is-active jarvis.service' | tail -n 1 || true)"
if [[ "$GCP_ACTIVE" != "active" ]]; then
  echo "GCP production (jarvis.service) is '${GCP_ACTIVE}', not active — refusing to migrate from a stopped DB." >&2
  exit 1
fi
echo "   GCP production: active; Azure app: configured"
echo "   GCP VM: $(gcp_vm_name) ($(gcp_vm_zone), ${GCP_IP:-?}); Azure VM: ${AZURE_VM_HOST}"

echo
echo "This will now:"
echo "  1. run a fresh GCS backup on GCP,"
echo "  2. STOP GCP production (writes pause; the app stays down until cutover or rollback),"
echo "  3. copy the SQLite snapshot to the Azure VM and start it there."
echo
confirm "Proceed with the database migration?" || { echo "Aborted."; exit 1; }
confirm "Confirmed: production will be briefly down during the copy?" || { echo "Aborted."; exit 1; }

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
db_copy="$tmpdir/jarvis.db"

echo
echo "==> [1/6] Fresh GCS backup on the GCP VM"
gcp_ssh 'sudo systemctl start jarvis-backup.service' || { echo "GCP backup failed; nothing was stopped." >&2; exit 1; }
echo "   GCS backup completed."

echo "==> [2/6] Stopping GCP production (write pause starts now)"
gcp_ssh 'sudo systemctl stop jarvis.service'
GCP_STOPPED=1
echo "   stopped."

echo "==> [3/6] Snapshotting + copying the GCP database"
gcp_ssh 'sudo sqlite3 /mnt/data/jarvis.db ".backup /tmp/jarvis-cutover.db" && sudo chmod 0644 /tmp/jarvis-cutover.db'
remote_sum="$(gcp_ssh 'sudo sha256sum /tmp/jarvis-cutover.db' | awk '{print $1}')"
gcp_scp_from /tmp/jarvis-cutover.db "$db_copy"
gcp_ssh 'sudo rm -f /tmp/jarvis-cutover.db'
local_sum="$(shasum -a 256 "$db_copy" | awk '{print $1}')"
integrity="$(sqlite3 "$db_copy" 'PRAGMA integrity_check;')"
if [[ "$integrity" != "ok" ]]; then
  echo "Copied database failed PRAGMA integrity_check: ${integrity}" >&2
  exit 1
fi
if [[ "$local_sum" != "$remote_sum" ]]; then
  echo "Checksum mismatch: gcp=${remote_sum} local=${local_sum}" >&2
  exit 1
fi
echo "   sha256 ${local_sum} (matches GCP); integrity_check ok; size $(du -h "$db_copy" | cut -f1)"

mkdir -p "$REPO_ROOT/data/azure-cutover"
cp "$db_copy" "$REPO_ROOT/data/azure-cutover/jarvis-${STAMP}.db"
echo "   saved a local safety copy at data/azure-cutover/jarvis-${STAMP}.db"

echo "==> [4/6] Installing the database on the Azure VM and starting it"
azure_ssh 'sudo systemctl stop jarvis.service 2>/dev/null || true'
azure_scp_to "$db_copy" "/tmp/jarvis-cutover.db"
remote_install_sum="$(azure_ssh "set -e
  sudo install -o root -g root -m 0644 /tmp/jarvis-cutover.db /mnt/data/jarvis.db
  sudo rm -f /tmp/jarvis-cutover.db /mnt/data/jarvis.db-wal /mnt/data/jarvis.db-shm
  sudo sha256sum /mnt/data/jarvis.db | awk '{print \$1}'
  sudo sqlite3 /mnt/data/jarvis.db 'PRAGMA integrity_check;'")"
echo "$remote_install_sum" | sed 's/^/   /'
if ! grep -qx "ok" <<<"$remote_install_sum"; then
  echo "Azure database integrity check did not return ok" >&2
  exit 1
fi
azure_ssh 'sudo systemctl start jarvis.service'
wait_for_azure_health || { echo "Azure app did not become healthy with the migrated DB" >&2; exit 1; }

echo "==> [5/6] Verifying the database on Azure"
azure_tables="$(azure_ssh "sudo sqlite3 /mnt/data/jarvis.db '.tables' | wc -w")"
echo "   Azure DB tables: ${azure_tables}"

echo "==> [6/6] Running the Azure backup once"
azure_ssh 'sudo systemctl start jarvis-backup.service && sudo journalctl -u jarvis-backup.service -n 5 --no-pager' | sed 's/^/   /'

COMPLETE=1
if [[ "$KEEP_GCP_RUNNING" == "1" ]]; then
  echo
  echo "!! KEEP_GCP_RUNNING=1: restarting GCP production. The two databases will"
  echo "!! diverge as soon as either receives writes — cut over (or stop GCP again) soon."
  gcp_ssh 'sudo systemctl start jarvis.service'
fi

cat <<EOF

==> Migration complete.

GCP production: $( [[ "$KEEP_GCP_RUNNING" == "1" ]] && echo "restarted (divergence risk — finish the cutover now)" || echo "STOPPED (as intended — no split-brain)" )
Azure production: running locally on 127.0.0.1:8000 with the migrated data.

Next (docs/runbook/production-azure.md, "Cutover"):
  1. change GoDaddy A records for @ and www from ${GCP_IP:-<GCP IP>} to ${AZURE_VM_HOST} (TTL 600)
  2. make azure-cutover-verify     # waits for DNS, starts Caddy, verifies HTTPS + cert
  3. make azure-cutover-finalize   # disables GCP prod units (staging untouched), flips PROD_DEPLOY_TARGET=azure

Rollback at any point: deploy/scripts/azure-rollback.sh (restarts GCP production).
EOF
