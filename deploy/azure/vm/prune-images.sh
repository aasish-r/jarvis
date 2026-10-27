#!/usr/bin/env bash
# Reclaim disk on the Azure VM by deleting images no running container uses.
# Run daily by jarvis-prune.timer. Safe: Docker refuses to remove images that
# are in use, so the pinned production image survives.
set -euo pipefail

docker image prune -af
docker system df
