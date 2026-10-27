#!/usr/bin/env bash
# Health watchdog for the Azure production VM — runs every 2 minutes from
# jarvis-watchdog.timer.
#
# Policy: three consecutive local health-check failures restart jarvis.service
# and are logged loudly (journal + state file). Two guards keep it from fighting
# the operator:
#
#  - Before first deploy there is no /etc/jarvis/.env or /etc/jarvis/image.env,
#    so it exits silently instead of restart-looping a service that was never
#    configured.
#  - After a restart it resets the counter; the next timer run starts fresh
#    while the container boots, so one slow boot cannot trigger a restart storm.
#    During cutover rollback, `ubuntu@vm$ sudo touch /etc/jarvis/watchdog.disabled`
#    parks it.
set -euo pipefail

STATE_DIR=/var/lib/jarvis-health
COUNT_FILE="${STATE_DIR}/consecutive_failures"
HEALTH_URL="http://127.0.0.1:8000/api/health"

if [[ -e /etc/jarvis/watchdog.disabled ]]; then
  exit 0
fi
if [[ ! -s /etc/jarvis/.env || ! -s /etc/jarvis/image.env ]]; then
  # Not deployed yet (fresh VM / pre-cutover). Nothing to watch.
  exit 0
fi

mkdir -p "$STATE_DIR"
count=0
if [[ -f "$COUNT_FILE" ]]; then
  count="$(cat "$COUNT_FILE" 2>/dev/null || echo 0)"
fi
[[ "$count" =~ ^[0-9]+$ ]] || count=0

if curl -fsS -m 5 -o /dev/null "$HEALTH_URL"; then
  if (( count > 0 )); then
    logger -t jarvis-watchdog -p daemon.notice "health recovered after ${count}/${WATCHDOG_FAILURE_THRESHOLD:-3} failure(s)"
  fi
  echo 0 > "$COUNT_FILE"
  exit 0
fi

count=$((count + 1))
echo "$count" > "$COUNT_FILE"
threshold="${WATCHDOG_FAILURE_THRESHOLD:-3}"
logger -t jarvis-watchdog -p daemon.err "local health check failed (${count}/${threshold})"

if (( count >= threshold )); then
  logger -t jarvis-watchdog -p daemon.alert "3 consecutive local health failures — restarting jarvis.service"
  echo "$(date -u +%FT%TZ) restarting jarvis.service after ${count} consecutive failures" \
    >> "${STATE_DIR}/restarts.log"
  echo 0 > "$COUNT_FILE"
  if ! systemctl restart jarvis.service; then
    logger -t jarvis-watchdog -p daemon.alert "restart of jarvis.service FAILED — manual intervention needed"
    exit 1
  fi
fi
