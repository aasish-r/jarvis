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
# RCA (2026-10-26): the ~300s stall is NOT a stale connection pool, MTU or
# memory pressure. Artifact Registry closes idle connections at ~240s, the VM
# holds no pooled registry sockets, and the peer is ACKed but silent for ~207s
# before the request resolves — i.e. a single registry request that Google's
# frontend occasionally leaves unanswered. The retry after it always succeeds
# in seconds, so a short first deadline turns a ~320s stall into ~60s. Later
# attempts get more headroom so a genuine cold pull of large layers can still
# finish (already-downloaded blobs persist, so retries continue the pull).
diagnose_pull() {
  # Capture the socket/daemon state of a timed-out attempt so the next
  # occurrence can be correlated with a registry frontend IP (GCP support
  # evidence). Never fail the deploy from here.
  local attempt="$1" log
  log="/var/log/jarvis-pull-diag-$(date -u +%Y%m%dT%H%M%SZ)-attempt${attempt}.log"
  {
    echo "== pull attempt ${attempt} timed out at $(date -u +%FT%TZ); image ${image}"
    echo "== resolved registry addresses"
    getent ahostsv4 "${registry%%:*}" 2>/dev/null | head -4
    uptime
    free -m
    echo "== established :443 sockets"
    ss -tinp state established '( dport = :443 )' 2>/dev/null | head -40
    echo "== docker journal (last 40 lines)"
    journalctl -u docker --no-pager -n 40 2>/dev/null
    echo "== dmesg tail"
    dmesg -T 2>/dev/null | tail -20
  } > "$log" 2>&1 || true
  echo "!! stalled-pull diagnostics written to ${log}"
  grep -m6 -E 'bytes_received|lastsnd|retrans' "$log" 2>/dev/null || true
}

export IMAGE="$image"
pulled=0
deadlines=(60 120 120) # ~300s total, and a stall costs only the first 60s
for attempt in 1 2 3; do
  deadline="${deadlines[$((attempt - 1))]}"
  started="$(date +%s)"
  echo "==> pull: attempt ${attempt}/3 (deadline ${deadline}s, registry ${registry})"
  if timeout "$deadline" docker compose -p "$project" -f "$compose_file" pull; then
    pulled=1
    break
  else
    rc=$?
  fi
  echo "!! pull attempt ${attempt} failed (rc=${rc}) after $(( $(date +%s) - started ))s"
  if [[ "$rc" -eq 124 ]]; then diagnose_pull "$attempt"; fi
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

# ── reclaim disk, later ───────────────────────────────────────────────────
# Delete images no container uses, 5 minutes from now, once the app has booted.
# Removing old layers took up to ~66s on this VM's disk, so pruning in the
# deploy put that on every deploy's critical path (first after the smoke test
# as its own SSH call, then before the pull). `until=30m` spares any image
# built in the last 30 minutes: a prune that lands during the next deploy can't
# delete the image it has just pulled, and a failed deploy's image survives for
# forensics. Never fails the deploy.
if command -v systemd-run >/dev/null; then
  systemd-run --quiet --collect --on-active=300 \
    "$(command -v docker)" image prune -af --filter until=30m \
    || echo "!! could not schedule the image prune; continuing"
else
  echo "!! systemd-run missing; skipping the image prune"
fi
