#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)/deploy/terraform"
VM="$(terraform output -raw vm_name)"
ZONE="$(terraform output -raw vm_zone)"
exec gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap "$@"
