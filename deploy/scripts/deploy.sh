#!/usr/bin/env bash
# Build + push + restart. Backbone of `make deploy`.
#
# ENV=staging (default) deploys the staging container on the production VM.
# ENV=prod deploys the production container.
#
# Both environments share one VM and one Artifact Registry, so they use the
# same VM name/zone. They differ only in service unit, compose project, port,
# env file, image tag and smoke-test URL.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

ENV="${ENV:-staging}"
TFDIR=deploy/terraform
AR_URL="$(cd $TFDIR && terraform output -raw artifact_registry_url)"
REPO="${AR_URL}/jarvis"
VM_NAME="$(cd $TFDIR && terraform output -raw vm_name)"
VM_ZONE="$(cd $TFDIR && terraform output -raw vm_zone)"

case "$ENV" in
  staging)
    SERVICE=jarvis-staging.service
    WORKDIR=/opt/jarvis-staging
    COMPOSE=docker-compose.staging.yml
    IMAGE_ENV=/etc/jarvis-staging/image.env
    PROJECT=jarvis-staging
    ENV_TAG=staging
    URL="$(cd $TFDIR && terraform output -raw staging_url)"
    ;;
  prod)
    SERVICE=jarvis.service
    WORKDIR=/opt/jarvis
    COMPOSE=docker-compose.prod.yml
    IMAGE_ENV=/etc/jarvis/image.env
    PROJECT=jarvis
    ENV_TAG=latest
    URL="$(cd $TFDIR && terraform output -raw url)"
    ;;
  *)
    echo "Unknown ENV='$ENV' (expected staging or prod)." >&2
    exit 2
    ;;
esac

# Pin the exact commit SHA so staging and prod can run different builds from
# the same image repository, and prod can promote the image staging tested.
FULL_SHA="$(git rev-parse --verify "${TAG:-HEAD}")"
IMAGE="${REPO}:sha-${FULL_SHA}"

# Run a script on the VM as root over the existing SSH call.
#
# The script is streamed with the command instead of scp-ed, because each extra
# `gcloud compute ssh` pays ~9-13s of IAP tunnel setup. base64 keeps the
# script's newlines and quotes intact; every argument is a space-free value, so
# the remote argv needs no quoting.
remote_root() {
  local script="$1"
  shift
  [[ -f "$script" ]] || { echo "Missing remote script: ${script}" >&2; return 1; }
  local payload
  payload="$(base64 < "$script" | tr -d '\n')"
  # An empty payload would make the remote `bash -s` a silent no-op.
  [[ -n "$payload" ]] || { echo "Failed to encode ${script}" >&2; return 1; }
  gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
    --command="printf %s ${payload} | base64 -d | sudo bash -s -- $*"
}

# ── safety rails ──
if [[ -z "${ALLOW_DIRTY:-}" ]] && ! git diff-index --quiet HEAD --; then
  echo "Refusing to deploy a dirty tree. Commit or set ALLOW_DIRTY=1." >&2
  exit 1
fi

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [[ -z "${ALLOW_BRANCH:-}" && "$BRANCH" != "main" ]]; then
  echo "Refusing to deploy from non-main branch '$BRANCH'. Set ALLOW_BRANCH=1 to override." >&2
  exit 1
fi

# ── build + push, or promote an existing (CI-built) image ──
if [[ -n "${PROMOTE_ONLY:-}" ]]; then
  echo "==> Promoting existing image ${IMAGE}"
  if ! gcloud artifacts docker tags list "${AR_URL}" \
      --filter="tag:sha-${FULL_SHA}" --format='value(tag)' | grep -q .; then
    echo "No image sha-${FULL_SHA} in Artifact Registry. Push the commit to main" >&2
    echo "(staging build) or re-run the release workflow before promoting." >&2
    exit 1
  fi
else
  echo "==> Building ${IMAGE}"
  gcloud --quiet auth configure-docker "${AR_URL%%/*}" >/dev/null 2>&1 || true
  docker buildx build --platform linux/amd64 \
    -t "$IMAGE" -t "${REPO}:${ENV_TAG}" --push .
fi

# ── pin + pre-pull + restart on VM (one SSH round-trip) ──
# remote-deploy.sh pins the image, pulls it, and only then restarts the
# service. A failed/stalled pull aborts before the running container is
# touched, so the old container keeps serving traffic.
echo "==> Deploying ${IMAGE} to ${SERVICE} on ${VM_NAME}"
remote_root deploy/scripts/remote-deploy.sh \
  "$IMAGE" "$IMAGE_ENV" "$WORKDIR" "$COMPOSE" "$PROJECT" "$SERVICE"

# ── smoke test (Caddy may take ~30s to provision TLS on first-ever deploy) ──
# Poll every 2s so a fast boot is not rounded up to the next tick; 300s total
# budget covers the observed 53-149s boots.
echo "==> Smoke test: ${URL}/api/health"
DEADLINE=$((SECONDS + 300))
ATTEMPT=0
HEALTHY=0
while (( SECONDS < DEADLINE )); do
  ATTEMPT=$((ATTEMPT + 1))
  if curl -fsS --max-time 5 -o /dev/null "${URL}/api/health"; then
    echo "    healthy after ${ATTEMPT} attempt(s)."
    HEALTHY=1
    break
  fi
  echo "    attempt ${ATTEMPT}: not healthy yet; retrying in 2s"
  sleep 2
done

if [[ "$HEALTHY" -ne 1 ]]; then
  echo "Smoke test failed after ${ATTEMPT} attempts (~300s)." >&2
  exit 1
fi

# ── post-deploy prune ──
# Reclaim disk by deleting all images not in use by a running container.
# Both the prod and staging containers are running, so their images survive.
# Only runs on smoke-test success — failed deploys leave images alone for forensics.
echo "==> Pruning unused images on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='sudo docker image prune -af && sudo docker system df'
