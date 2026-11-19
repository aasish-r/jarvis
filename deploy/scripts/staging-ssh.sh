#!/usr/bin/env bash
# SSH into the GCP VM, which runs staging (jarvis-staging.service) since
# production moved to Azure. Extra args go to `gcloud compute ssh`, e.g.
#   deploy/scripts/staging-ssh.sh --command='systemctl status jarvis-staging'
# Production is deploy/scripts/ssh.sh.
#
# The VM comes from the deploy/terraform outputs (remote state: run
# `make tf-init PROJECT_ID=<project>` once per checkout), or GCP_VM_NAME /
# GCP_VM_ZONE when set.
set -euo pipefail
TFDIR="$(git rev-parse --show-toplevel)/deploy/terraform"
VM="${GCP_VM_NAME:-$(terraform -chdir="$TFDIR" output -raw vm_name 2>/dev/null || true)}"
ZONE="${GCP_VM_ZONE:-$(terraform -chdir="$TFDIR" output -raw vm_zone 2>/dev/null || true)}"
if [[ -z "$VM" || -z "$ZONE" ]]; then
  echo "Cannot read vm_name/vm_zone from deploy/terraform." >&2
  echo "Run 'make tf-init PROJECT_ID=<project>' once in this checkout, or set GCP_VM_NAME and GCP_VM_ZONE." >&2
  exit 1
fi
exec gcloud compute ssh "$VM" --zone="$ZONE" --tunnel-through-iap "$@"
