#!/usr/bin/env bash
# Install the systemd unit files and env loaders from this repo onto the live VM.
#
# Idempotent and disruption-free: it only copies the files and runs
# `systemctl daemon-reload`. It never starts, stops or restarts a unit, so it can
# be run on the live VM without touching production traffic.
#
# ExecStart/ExecStop and load-env.sh changes take effect on the *next restart* of
# a unit, i.e. the next deploy (or an explicit `systemctl restart <unit>`). This
# script does not perform that restart.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

TFDIR=deploy/terraform
VM_NAME="$(cd $TFDIR && terraform output -raw vm_name)"
VM_ZONE="$(cd $TFDIR && terraform output -raw vm_zone)"

# Optional explicit SSH key for environments where gcloud's per-user default key
# is not the one registered on the VM (the other scripts here use the default).
gcloud_opts=(--zone="$VM_ZONE" --tunnel-through-iap --quiet)
if [[ -n "${SSH_KEY_FILE:-}" ]]; then
  gcloud_opts+=(--ssh-key-file="$SSH_KEY_FILE")
fi

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

cp deploy/vm/jarvis.service deploy/vm/jarvis-staging.service \
   deploy/vm/load-env.sh deploy/vm/load-env-staging.sh "$tmpdir"/

cat > "$tmpdir/remote-sync.sh" <<'REMOTE'
#!/usr/bin/env bash
set -euo pipefail

# Verify before installing: a malformed unit must never replace a working one.
systemd-analyze verify /tmp/vm-sync/jarvis.service /tmp/vm-sync/jarvis-staging.service

for unit in jarvis.service jarvis-staging.service; do
  install -m 0644 "/tmp/vm-sync/$unit" "/etc/systemd/system/$unit"
done

# Env loaders are read by ExecStartPre on the next restart. They only read
# secrets, so replacing them is safe while the services keep running.
install -m 0755 /tmp/vm-sync/load-env.sh /opt/jarvis/load-env.sh
install -m 0755 /tmp/vm-sync/load-env-staging.sh /opt/jarvis-staging/load-env.sh

systemctl daemon-reload

# Prove what systemd now sees. Nothing was restarted, so the running containers
# keep serving until the next deploy.
systemctl cat jarvis.service jarvis-staging.service | grep -E '^Exec(Start|Stop)='
systemctl is-active jarvis.service jarvis-staging.service
REMOTE
chmod +x "$tmpdir/remote-sync.sh"

echo "==> Copying VM files to ${VM_NAME}"
gcloud compute ssh "$VM_NAME" "${gcloud_opts[@]}" \
  --command='rm -rf /tmp/vm-sync && mkdir -p /tmp/vm-sync'
gcloud compute scp \
  "$tmpdir"/jarvis.service "$tmpdir"/jarvis-staging.service \
  "$tmpdir"/load-env.sh "$tmpdir"/load-env-staging.sh \
  "$tmpdir"/remote-sync.sh "${VM_NAME}:/tmp/vm-sync/" "${gcloud_opts[@]}"

echo "==> Installing files (daemon-reload only; no unit is restarted)"
gcloud compute ssh "$VM_NAME" "${gcloud_opts[@]}" \
  --command='sudo bash /tmp/vm-sync/remote-sync.sh'
