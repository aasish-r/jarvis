#!/usr/bin/env bash
# Download the latest production SQLite DB to ./data/prod-snapshot.db.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
TFDIR=deploy/terraform
BUCKET="$(cd $TFDIR && terraform output -raw backup_bucket)"
LATEST="$(gcloud storage ls "gs://${BUCKET}/" | sort | tail -1)"

mkdir -p data
gcloud storage cp "$LATEST" data/prod-snapshot.db
echo "Downloaded $LATEST -> data/prod-snapshot.db"
