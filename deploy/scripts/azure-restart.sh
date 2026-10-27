#!/usr/bin/env bash
# Restart the jarvis unit on the Azure VM and wait for the local health endpoint.
# This is the "apply a rotated secret" step: make azure-env-push && make azure-restart
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

echo "==> Restarting jarvis.service on ${AZURE_VM_HOST}"
azure_ssh 'sudo systemctl restart jarvis.service && systemctl status jarvis.service --no-pager | head -12'

DEADLINE=$((SECONDS + 300))
ATTEMPT=0
while (( SECONDS < DEADLINE )); do
  ATTEMPT=$((ATTEMPT + 1))
  if azure_ssh 'curl -fsS -m 5 -o /dev/null http://127.0.0.1:8000/api/health'; then
    echo "    healthy after ${ATTEMPT} attempt(s)."
    exit 0
  fi
  echo "    attempt ${ATTEMPT}: not healthy yet; retrying in 2s"
  sleep 2
done
echo "Local health check failed after ~300s." >&2
exit 1
