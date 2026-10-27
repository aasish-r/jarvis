#!/usr/bin/env bash
# Tail the production app logs on the Azure VM.
#
#   deploy/scripts/azure-logs.sh           # journalctl -u jarvis -f
#   UNIT=caddy deploy/scripts/azure-logs.sh
#   LINES=200 deploy/scripts/azure-logs.sh  # last 200 lines, no follow
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

UNIT="${UNIT:-jarvis}"
FOLLOW="${FOLLOW:-1}"
if [[ "$FOLLOW" == "1" ]]; then
  exec ssh "${AZURE_SSH_OPTS[@]}" "$AZURE_VM_USER@$AZURE_VM_HOST" \
    "sudo journalctl -u ${UNIT} -n ${LINES:-200} -f --no-pager"
else
  azure_ssh "sudo journalctl -u ${UNIT} -n ${LINES:-200} --no-pager"
fi
