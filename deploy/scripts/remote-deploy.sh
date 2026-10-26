#!/usr/bin/env bash
# Deploy the pinned image on the VM, inside one SSH round-trip.
#
#   remote-deploy.sh <image> <image-env> <workdir> <compose-file> <project> <unit>
#
# Runs as root: callers stream this file over their existing
# `gcloud compute ssh --command` as `... | sudo bash -s -- <args...>` instead of
# scp-ing it, because a second IAP tunnel costs ~9-13s. Every argument is a
# plain space-free value, so the remote argv needs no quoting.
#
# Order is deliberate: pull, pin, then restart. A failed pull exits before the
# image env file is rewritten and before `systemctl restart` runs, so the old
# container keeps serving its old image AND the unit still points at the last
# image that pulled successfully (a later restart cannot pick up a bad pin).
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

cd "$workdir"

# ── registry auth ─────────────────────────────────────────────────────────
# Authenticate the pull with a one-hour OAuth token from the metadata server,
# written to a private Docker config, instead of the default
# `docker-credential-gcloud` helper. gcloud on this VM is a snap whose cold
# start costs 1-60s per invocation, and the helper runs on every pull.
docker_config=/run/jarvis-deploy
cleanup() { rm -rf "$docker_config"; }
trap cleanup EXIT

registry="${image%%/*}"
token=""
if command -v curl >/dev/null && command -v jq >/dev/null; then
  token="$(curl -fsS --max-time 5 -H 'Metadata-Flavor: Google' \
    'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token' \
    | jq -r '.access_token // empty')" || token=""
fi
if [[ -n "$token" ]]; then
  install -d -m 0700 "$docker_config"
  printf '{"auths":{"%s":{"auth":"%s"}}}' "$registry" \
    "$(printf '_dcgcloud_token:%s' "$token" | base64 -w0)" > "$docker_config/config.json"
  chmod 0600 "$docker_config/config.json"
  export DOCKER_CONFIG="$docker_config"
else
  echo "!! no metadata token; falling back to the docker credential helper"
fi

# ── pull ──────────────────────────────────────────────────────────────────
# dockerd occasionally leaves the registry request waiting for its own ~300s
# deadline: the daemon logs nothing, transfers nothing, then finishes the pull
# in seconds once it unblocks (seen in ~60% of deploys, slow runs cluster at
# 312-321s). Neither the CLI nor the daemon bounds that wait, so we do: shoot
# the stalled attempt after 90s and retry. The pull is idempotent, so a retry
# either completes it or changes nothing. The second attempt gets a longer
# deadline so a genuine cold pull of a large layer (new dependencies) can
# still finish.
export IMAGE="$image"
pulled=0
for attempt in 1 2; do
  if [[ "$attempt" -eq 1 ]]; then deadline=90; else deadline=300; fi
  echo "==> pull: attempt ${attempt}/2 (${deadline}s deadline)"
  if timeout "$deadline" docker compose -p "$project" -f "$compose_file" pull; then
    pulled=1
    break
  fi
  echo "!! pull attempt ${attempt} failed or stalled"
  sleep 2
done

if [[ "$pulled" -ne 1 ]]; then
  echo "!! pull failed; ${unit} was not restarted and keeps running its old image" >&2
  exit 1
fi

echo "==> pin: ${image} -> ${image_env}"
printf 'IMAGE=%s\n' "$image" > "$image_env"

echo "==> restart: ${unit}"
systemctl restart "$unit"
sleep 3
systemctl status "$unit" --no-pager
