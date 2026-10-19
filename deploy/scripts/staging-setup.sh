#!/usr/bin/env bash
# Install (or refresh) the staging service on the existing production VM.
#
# cloud-init carries the same setup so a rebuilt VM comes up with staging
# already installed; this script patches the *live* VM without a reboot and is
# idempotent. It does NOT start the staging container: the first staging deploy
# pulls the image and restarts the unit.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

TFDIR=deploy/terraform
VM_NAME="$(cd $TFDIR && terraform output -raw vm_name)"
VM_ZONE="$(cd $TFDIR && terraform output -raw vm_zone)"
AR_URL="$(cd $TFDIR && terraform output -raw artifact_registry_url)"
STAGING_IMAGE="${AR_URL}/jarvis:staging"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

cp deploy/vm/docker-compose.staging.yml \
   deploy/vm/jarvis-staging.service \
   deploy/vm/load-env-staging.sh \
   deploy/vm/Caddyfile.tmpl \
   "$tmpdir"/
printf 'IMAGE=%s\n' "$STAGING_IMAGE" > "$tmpdir/staging-image.env"

cat > "$tmpdir/remote-setup.sh" <<'REMOTE'
#!/usr/bin/env bash
set -euo pipefail

mkdir -p /opt/jarvis-staging /etc/jarvis-staging /mnt/data/staging
install -m 0644 /tmp/staging/docker-compose.staging.yml /opt/jarvis-staging/docker-compose.staging.yml
install -m 0755 /tmp/staging/load-env-staging.sh /opt/jarvis-staging/load-env.sh
install -m 0644 /tmp/staging/jarvis-staging.service /etc/systemd/system/jarvis-staging.service

# Caddyfile now serves both prod and staging site blocks.
install -m 0644 /tmp/staging/Caddyfile.tmpl /etc/caddy/Caddyfile

# Seed the image only if a deploy has not already pinned one.
if [ ! -f /etc/jarvis-staging/image.env ]; then
  install -m 0644 /tmp/staging/staging-image.env /etc/jarvis-staging/image.env
fi

# 1 GB swap on the data disk so staging can spill without touching the root
# disk or OOM-killing the production container.
if [ ! -f /mnt/data/swapfile ]; then
  fallocate -l 1G /mnt/data/swapfile
  chmod 600 /mnt/data/swapfile
  mkswap /mnt/data/swapfile
fi
grep -q '/mnt/data/swapfile' /etc/fstab || echo '/mnt/data/swapfile none swap sw,nofail 0 0' >> /etc/fstab
swapon /mnt/data/swapfile 2>/dev/null || true

/opt/jarvis-staging/load-env.sh

systemctl daemon-reload
systemctl enable jarvis-staging.service

caddy validate --config /etc/caddy/Caddyfile --envfile /etc/jarvis/.env
systemctl reload caddy
echo "Staging setup complete on this VM."
REMOTE
chmod +x "$tmpdir/remote-setup.sh"

echo "==> Copying staging payload to ${VM_NAME}"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='rm -rf /tmp/staging && mkdir -p /tmp/staging'
gcloud compute scp "$tmpdir"/* "${VM_NAME}:/tmp/staging/" \
  --zone="$VM_ZONE" --tunnel-through-iap --quiet

echo "==> Installing staging service"
gcloud compute ssh "$VM_NAME" --zone="$VM_ZONE" --tunnel-through-iap \
  --command='sudo bash /tmp/staging/remote-setup.sh'
