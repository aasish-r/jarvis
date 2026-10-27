#!/usr/bin/env bash
# Run the backup now on the Azure production VM and report where it landed.
# Safe to run any time; also proves the backup target actually works.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

echo "==> Running /opt/jarvis/backup.sh on ${AZURE_VM_HOST}"
azure_ssh 'sudo systemctl start jarvis-backup.service && sudo journalctl -u jarvis-backup.service -n 20 --no-pager'
