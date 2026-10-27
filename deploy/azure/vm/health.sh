#!/usr/bin/env bash
# Manual production health check for the Azure VM.
#
# Installed as /opt/jarvis/health.sh and symlinked to /usr/local/bin/jarvis-health,
# so `ssh jarvis@<ip> journalctl...` is not needed for the common glance:
#
#   make azure-health          # from the repo, runs this over SSH
#   sudo jarvis-health         # on the VM
#
# Read-only: it never restarts or mutates anything. Every probe is best-effort so
# one broken subsystem does not hide the rest of the report.
set -uo pipefail

echo "== Jarvis health @ $(date -u +%FT%TZ) ($(hostname))"
echo

echo "== uptime/load"
uptime || true
echo

echo "== memory / swap"
free -m || true
echo

echo "== disk"
df -h / /mnt/data 2>/dev/null || df -h / || true
echo

echo "== docker"
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}' 2>/dev/null || echo "docker not available"
echo

echo "== pinned image"
cat /etc/jarvis/image.env 2>/dev/null || echo "no /etc/jarvis/image.env (not deployed yet)"
echo

echo "== local health endpoint"
if body="$(curl -fsS -m 5 http://127.0.0.1:8000/api/health 2>&1)"; then
  echo "OK: $body"
else
  echo "FAILED: $body"
fi
echo

echo "== systemd units"
for unit in caddy.service jarvis.service jarvis-backup.timer jarvis-watchdog.timer \
  jarvis-prune.timer duckdns-update.timer; do
  printf '%-24s %s\n' "$unit" "$(systemctl is-active "$unit" 2>/dev/null || true)/$(systemctl is-enabled "$unit" 2>/dev/null || true)"
done
echo

echo "== watchdog state"
cat /var/lib/jarvis-health/consecutive_failures 2>/dev/null | sed 's/^/consecutive_failures: /' || true
tail -n 5 /var/lib/jarvis-health/restarts.log 2>/dev/null || echo "no watchdog restarts recorded"
echo

echo "== recent warnings/errors (last hour)"
journalctl --since "1 hour ago" -p warning --no-pager 2>/dev/null | tail -n 20 || true
echo

echo "== backup"
if command -v gcloud >/dev/null 2>&1; then
  tmpcfg="$(mktemp -d)"
  if CLOUDSDK_CONFIG="$tmpcfg" gcloud --quiet auth activate-service-account \
      --key-file=/etc/jarvis/gcp-sa.json >/dev/null 2>&1; then
    if [[ -n "${GCS_BACKUP_BUCKET:-}" ]]; then
      CLOUDSDK_CONFIG="$tmpcfg" gcloud --quiet storage ls \
        "gs://${GCS_BACKUP_BUCKET}/" --limit 5 2>/dev/null || echo "GCS listing failed"
    fi
  else
    echo "GCP key missing/invalid; no GCS backup check"
  fi
  rm -rf "$tmpcfg"
fi
echo

echo "== caddy certificate (if caddy is serving)"
if systemctl is-active --quiet caddy.service; then
  echo | timeout 10 openssl s_client -servername jarvis-assist.help -connect 127.0.0.1:443 2>/dev/null \
    | openssl x509 -noout -subject -issuer -dates 2>/dev/null || echo "TLS handshake failed"
else
  echo "caddy is not running (expected before DNS cutover)"
fi
