#!/usr/bin/env bash
# Build + push + restart. Backbone of `make deploy`.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

TFDIR=deploy/terraform
AR_URL="$(cd $TFDIR && terraform output -raw artifact_registry_url)"
VM_NAME="$(cd $TFDIR && terraform output -raw vm_name)"
VM_ZONE="$(cd $TFDIR && terraform output -raw vm_zone)"

TAG="${TAG:-$(git rev-parse --short HEAD)}"
IMAGE="${AR_URL}/jarvis:${TAG}"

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

# ── build + push ──
echo "==> Building ${IMAGE}"
gcloud --quiet auth configure-docker "${AR_URL%%/*}" >/dev/null 2>&1 || true
docker buildx build --platform linux/amd64 -t "$IMAGE" -t "${AR_URL}/jarvis:latest" --push .

# ── pre-pull on VM ──
# Pull the new image BEFORE touching the running container. If pull stalls,
# the old container keeps serving traffic and this step fails loudly.
echo "==> Pre-pulling image on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='sudo bash -c "set -a; . /etc/jarvis/image.env; set +a; cd /opt/jarvis && timeout 600 docker compose -f docker-compose.prod.yml pull"'

# ── restart on VM ──
echo "==> Restarting jarvis on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command="sudo systemctl restart jarvis.service && sleep 3 && sudo systemctl status jarvis.service --no-pager"

# ── smoke test (Caddy may take ~30s to provision TLS on first-ever deploy) ──
URL="$(cd $TFDIR && terraform output -raw url)"
echo "==> Smoke test: ${URL}/api/health"
HEALTHY=0
for i in $(seq 1 36); do
  if curl -fsS "${URL}/api/health" > /dev/null; then
    echo "    healthy."
    HEALTHY=1
    break
  fi
  echo "    attempt $i/12 failed; retrying in 5s"
  sleep 5
done

if [[ "$HEALTHY" -ne 1 ]]; then
  echo "Smoke test failed after 36 attempts (180s)." >&2
  exit 1
fi

# ── post-deploy prune ──
# Reclaim disk by deleting all images not in use by a running container.
# Only runs on smoke-test success — failed deploys leave images alone for forensics.
echo "==> Pruning unused images on ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='sudo docker image prune -af && sudo docker system df'
