#!/usr/bin/env bash
# Deploy a pinned image to the Azure production VM.
#
# This is the Azure counterpart of deploy/scripts/deploy.sh: it PROMOTES an image
# that CI already built and pushed to Artifact Registry (one-build-two-env model),
# pinning it as sha-<full-sha>. It never rebuilds by default.
#
# Usage:
#   make azure-deploy                 # deploy the current HEAD commit's image
#   make azure-deploy TAG=v1.2.0      # deploy the image for that tag's commit
#   make azure-deploy TAG=<sha> BUILD=1   # emergency: build+push this checkout first
#
# Pre-cutover this verifies the local container endpoint only (DNS still points at
# GCP); after cutover the same command also verifies HTTPS.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

GCP_REGION="${GCP_REGION:-us-central1}"
GCP_PROJECT_ID="${GCP_PROJECT_ID:-jarvis-495510}"
IMAGE_BASE="${IMAGE_BASE:-${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/jarvis/jarvis}"
SERVICE=jarvis.service
WORKDIR=/opt/jarvis
COMPOSE_FILE=docker-compose.prod.yml
IMAGE_ENV=/etc/jarvis/image.env
PROJECT=jarvis

FULL_SHA="$(git -C "$REPO_ROOT" rev-parse --verify "${TAG:-HEAD}")"
IMAGE="${IMAGE_BASE}:sha-${FULL_SHA}"

if [[ -n "${BUILD:-}" ]]; then
  if [[ -z "${ALLOW_DIRTY:-}" ]] && ! git -C "$REPO_ROOT" diff-index --quiet HEAD --; then
    echo "Refusing to build from a dirty tree. Commit or set ALLOW_DIRTY=1." >&2
    exit 1
  fi
  BRANCH="$(git -C "$REPO_ROOT" rev-parse --abbrev-ref HEAD)"
  if [[ -z "${ALLOW_BRANCH:-}" && "$BRANCH" != "main" ]]; then
    echo "Refusing to build from non-main branch '$BRANCH'. Set ALLOW_BRANCH=1 to override." >&2
    exit 1
  fi
  echo "==> Building ${IMAGE}"
  docker buildx build --platform linux/amd64 -t "$IMAGE" --push "$REPO_ROOT"
else
  # Anonymous-pull preflight: proves both that the repo is public and the image
  # exists, without any GCP credential, using the same token probe docker uses.
  echo "==> Preflight: ${IMAGE} must be anonymously pullable"
  IMAGE_BASE="$IMAGE_BASE" TAG="sha-${FULL_SHA}" \
    "$REPO_ROOT/deploy/scripts/azure-check-gar-public.sh"
fi

echo "==> Deploying ${IMAGE} to ${SERVICE} on ${AZURE_VM_HOST}"
azure_ssh_script "$REPO_ROOT/deploy/scripts/azure-remote-deploy.sh" \
  "$IMAGE" "$IMAGE_ENV" "$WORKDIR" "$COMPOSE_FILE" "$PROJECT" "$SERVICE"

# Pre-cutover, jarvis-assist.help still resolves to the GCP VM; the remote script
# already proved the Azure container healthy on 127.0.0.1:8000. After cutover,
# verify the public HTTPS path too.
PUBLIC_URL="https://jarvis-assist.help"
if [[ "$(dig +short jarvis-assist.help A @1.1.1.1 2>/dev/null | tr '\n' ' ')" == "$AZURE_VM_HOST " ]]; then
  echo "==> DNS points at Azure; verifying ${PUBLIC_URL}/api/health"
  azure_wait_for_https "$PUBLIC_URL" 300
else
  echo "==> DNS does not point at this VM yet (pre-cutover): local health verified."
  echo "    After the DNS cutover, run: make azure-cutover-verify"
fi

echo "==> Pruning unused images"
azure_ssh 'sudo docker image prune -af >/dev/null && sudo docker system df'
