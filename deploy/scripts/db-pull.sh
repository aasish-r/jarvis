#!/usr/bin/env bash
# Copy the live production SQLite DB (Azure VM, /mnt/data/jarvis.db) to
# ./data/prod-snapshot.db. Read-only for production: the snapshot is taken with
# SQLite's online backup API (consistent while the app keeps writing) into a
# temp file on the VM, copied down, then the temp file is removed.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

cd "$REPO_ROOT"
REMOTE_TMP="/tmp/jarvis-prod-snapshot-$$.db"
OUT="${OUT:-data/prod-snapshot.db}"

azure_ssh "sudo python3 -c \"import sqlite3; s = sqlite3.connect('file:/mnt/data/jarvis.db?mode=ro', uri=True); d = sqlite3.connect('$REMOTE_TMP'); s.backup(d); d.close(); s.close()\" && sudo chown \$(id -u):\$(id -g) $REMOTE_TMP"
trap 'azure_ssh "rm -f $REMOTE_TMP" || true' EXIT

mkdir -p "$(dirname "$OUT")"
scp "${AZURE_SSH_OPTS[@]}" "$AZURE_VM_USER@$AZURE_VM_HOST:$REMOTE_TMP" "$OUT"
echo "Copied ${AZURE_VM_HOST}:/mnt/data/jarvis.db -> $OUT"
