#!/usr/bin/env bash
# One-glance status of the Azure production VM: units, container, timers, disk,
# memory, local health. Read-only.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

azure_ssh 'sudo bash -s' <<'REMOTE'
set -uo pipefail
echo "== units"
systemctl status caddy jarvis jarvis-backup.timer jarvis-watchdog.timer jarvis-prune.timer duckdns-update.timer --no-pager 2>&1 | sed -n '1,120p'
echo
echo "== container"
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'
echo
echo "== timers"
systemctl list-timers 'jarvis-*' 'duckdns-*' --no-pager
echo
echo "== disk"
df -h / /mnt/data
echo
echo "== memory"
free -m
echo
echo "== pinned image"
cat /etc/jarvis/image.env 2>/dev/null || echo "not deployed yet"
echo
echo "== local health"
curl -fsS -m 5 http://127.0.0.1:8000/api/health && echo || echo "unhealthy"
REMOTE
