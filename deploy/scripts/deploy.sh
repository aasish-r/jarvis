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

# ── pin the image on the VM ──
echo "==> Pinning ${ENV} image on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command="sudo bash -c 'printf \"IMAGE=%s\\n\" ${IMAGE} > ${IMAGE_ENV}'"

# ── pre-pull on VM ──
# Pull the new image BEFORE touching the running container. If pull stalls,
# the old container keeps serving traffic and this step fails loudly.
echo "==> Pre-pulling image on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command="sudo bash -c 'set -a; . ${IMAGE_ENV}; set +a; cd ${WORKDIR} && timeout 600 docker compose -p ${PROJECT} -f ${COMPOSE} pull'"

# ── restart on VM ──
echo "==> Restarting ${SERVICE} on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command="sudo systemctl restart ${SERVICE} && sleep 3 && sudo systemctl status ${SERVICE} --no-pager"

# ── smoke test (Caddy may take ~30s to provision TLS on first-ever deploy) ──
echo "==> Smoke test: ${URL}/api/health"
HEALTHY=0
for i in $(seq 1 36); do
  if curl -fsS "${URL}/api/health" > /dev/null; then
    echo "    healthy."
    HEALTHY=1
    break
  fi
  echo "    attempt $i/36 failed; retrying in 5s"
  sleep 5
done

if [[ "$HEALTHY" -ne 1 ]]; then
  echo "Smoke test failed after 36 attempts (180s)." >&2
  exit 1
fi

# ── post-deploy prune ──
# Reclaim disk by deleting all images not in use by a running container.
# Both the prod and staging containers are running, so their images survive.
# Only runs on smoke-test success — failed deploys leave images alone for forensics.
echo "==> Pruning unused images on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='sudo docker image prune -af && sudo docker system df'
