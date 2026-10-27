#!/usr/bin/env bash
# Pull, pin and restart the production container on the Azure VM. Runs AS ROOT,
# streamed over SSH by deploy/scripts/azure-deploy.sh and by the GitHub Actions
# deploy-prod workflow (`sudo bash -s -- <args...>`), so it has no dependencies
# on the checkout.
#
#   azure-remote-deploy.sh <image> <image-env> <workdir> <compose-file> <project> <unit>
#
# The image lives in the private-by-default GCP Artifact Registry. The Azure VM
# has no GCP identity, so the repository is made anonymously pullable once and
# this script pulls with no registry credentials at all. If the pull is denied,
# the message prints the exact one-time gcloud command.
#
# Order is deliberate (same invariant as deploy/scripts/remote-deploy.sh): pull,
# then pin, then restart. A failed pull exits before the image env file is
# rewritten, so the old container keeps serving its old image.
set -euo pipefail

if [[ "$#" -ne 6 ]]; then
  echo "usage: $0 <image> <image-env> <workdir> <compose-file> <project> <unit>" >&2
  exit 2
fi

image="$1"
image_env="$2"
workdir="$3"
compose_file="$4"
project="$5"
unit="$6"

if [[ ! -f /etc/jarvis/.env ]]; then
  echo "!! /etc/jarvis/.env is missing; run 'make azure-env-push' first." >&2
  exit 1
fi

cd "$workdir"
export IMAGE="$image"

# Retries mirror the GCP deploy: a registry request can occasionally hang around
# ~60s on an otherwise healthy connection. A short first deadline turns a stall
# into a cheap retry; already-downloaded blobs persist across attempts.
pulled=0
pull_log="$(mktemp)"
trap 'rm -f "$pull_log"' EXIT
deadlines=(60 120 120)
for attempt in 1 2 3; do
  deadline="${deadlines[$((attempt - 1))]}"
  started="$(date +%s)"
  echo "==> pull: attempt ${attempt}/3 (deadline ${deadline}s)"
  if timeout "$deadline" docker compose -p "$project" -f "$compose_file" pull 2>&1 | tee "$pull_log"; then
    pulled=1
    break
  fi
  echo "!! pull attempt ${attempt} failed after $(( $(date +%s) - started ))s"
  sleep 2
done

if [[ "$pulled" -ne 1 ]]; then
  echo "!! pull failed; ${unit} was NOT restarted and keeps running its old image" >&2
  if grep -qiE 'unauthorized|denied|authentication required' "$pull_log"; then
    cat >&2 <<EOF
!! The Artifact Registry repository is not publicly readable from this VM.
   Make it anonymously pullable once (see docs/runbook/production-azure.md):

     gcloud artifacts repositories add-iam-policy-binding jarvis \\
       --location=us-central1 --member=allUsers --role=roles/artifactregistry.reader

   Undo with remove-iam-policy-binding when the repository should be private again.
EOF
  elif grep -qiE 'manifest unknown|not found' "$pull_log"; then
    echo "!! That image tag does not exist. Push the commit to main first (CI builds sha-<sha>), then retry." >&2
  fi
  exit 1
fi

echo "==> pin: ${image} -> ${image_env}"
printf 'IMAGE=%s\n' "$image" > "$image_env"

echo "==> restart: ${unit}"
systemctl restart "$unit"
systemctl status "$unit" --no-pager | head -15

# App boot dominates; poll tightly so a fast boot is not rounded to a 10s tick.
deadline=$((SECONDS + 300))
attempt=0
while (( SECONDS < deadline )); do
  attempt=$((attempt + 1))
  if curl -fsS -m 5 -o /dev/null http://127.0.0.1:8000/api/health; then
    echo "==> healthy after ${attempt} attempt(s)"
    exit 0
  fi
  echo "==> attempt ${attempt}: not healthy yet; retrying in 2s"
  sleep 2
done

echo "!! container did not become healthy within ~300s" >&2
journalctl -u "$unit" -n 60 --no-pager >&2 || true
exit 1
