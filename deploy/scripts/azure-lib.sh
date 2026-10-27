#!/usr/bin/env bash
# Shared helpers for the Azure production scripts. Source this file; do not run it.
#
# Everything reads the Terraform outputs from deploy/azure, so the scripts need
# `make azure-init && make azure-apply` to have run at least once. Values can be
# overridden with AZURE_VM_HOST / AZURE_VM_USER / AZURE_SSH_KEY (handy when
# Terraform state is on another machine, or for a rollback VM).
set -euo pipefail

REPO_ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
AZURE_TFDIR="$REPO_ROOT/deploy/azure"
GCP_TFDIR="$REPO_ROOT/deploy/terraform"

azure_tf_output() {
  local name="$1" value
  # `terraform output` exits 0 with an empty value when the stack has not been
  # applied yet, so treat empty as missing.
  if ! value="$(terraform -chdir="$AZURE_TFDIR" output -raw "$name" 2>/dev/null)" || [[ -z "$value" ]]; then
    echo "Cannot read Terraform output '$name' from deploy/azure (missing or empty)." >&2
    echo "Run 'make azure-init && make azure-apply' first (or set AZURE_VM_HOST/AZURE_VM_USER/AZURE_SSH_KEY)." >&2
    return 1
  fi
  printf '%s' "$value"
}

gcp_tf_output() {
  terraform -chdir="$GCP_TFDIR" output -raw "$1" 2>/dev/null
}

# Resolve connection details eagerly so a missing/unapplied stack produces one
# clear message instead of a confusing blank-host failure later.
if [[ -z "${AZURE_VM_HOST:-}" ]]; then
  if ! AZURE_VM_HOST="$(azure_tf_output public_ip)"; then
    echo "Hint: deploy/scripts/azure-setup-wizard.sh provisions the stack; or set AZURE_VM_HOST/AZURE_VM_USER/AZURE_SSH_KEY yourself." >&2
    exit 1
  fi
fi
if [[ -z "${AZURE_VM_USER:-}" ]]; then
  if ! AZURE_VM_USER="$(azure_tf_output ssh_user)"; then exit 1; fi
fi
if [[ -z "${AZURE_SSH_KEY:-}" ]]; then
  if ! AZURE_SSH_KEY="$(azure_tf_output ssh_public_key_path)"; then exit 1; fi
fi
if [[ "$AZURE_SSH_KEY" == *.pub ]]; then
  AZURE_SSH_KEY="${AZURE_SSH_KEY%.pub}"
fi
export AZURE_VM_HOST AZURE_VM_USER AZURE_SSH_KEY

AZURE_SSH_OPTS=(
  -i "$AZURE_SSH_KEY"
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=10
  -o ServerAliveInterval=15
  -o ServerAliveCountMax=4
)

require_azure_ssh_key() {
  if [[ ! -r "$AZURE_SSH_KEY" ]]; then
    echo "SSH private key not readable: $AZURE_SSH_KEY" >&2
    echo "Set AZURE_SSH_KEY=/path/to/private_key or check the ssh_public_key_path tfvar." >&2
    exit 1
  fi
}

# Run a command on the Azure VM as the admin user (passwordless sudo is set up by
# the Azure Ubuntu image, so prefix with sudo where needed).
azure_ssh() {
  require_azure_ssh_key
  ssh "${AZURE_SSH_OPTS[@]}" "$AZURE_VM_USER@$AZURE_VM_HOST" "$@"
}

# Stream a local script over SSH and run it as root with the given args. Same
# pattern as deploy/scripts/remote-deploy.sh: one connection, base64 preserves
# newlines/quotes, args must be space-free.
azure_ssh_script() {
  local script="$1"
  shift
  require_azure_ssh_key
  [[ -f "$script" ]] || { echo "Missing remote script: $script" >&2; return 1; }
  local payload
  payload="$(base64 < "$script" | tr -d '\n')"
  [[ -n "$payload" ]] || { echo "Failed to encode $script" >&2; return 1; }
  ssh "${AZURE_SSH_OPTS[@]}" "$AZURE_VM_USER@$AZURE_VM_HOST" \
    "printf %s $payload | base64 -d | sudo bash -s -- $*"
}

azure_scp_to() {
  # azure_scp_to <local> <remote-path>   (remote path is relative to home)
  require_azure_ssh_key
  scp "${AZURE_SSH_OPTS[@]}" "$1" "$AZURE_VM_USER@$AZURE_VM_HOST:$2"
}

# Wait until SSH answers; cloud-init can take ~10 minutes on first boot.
azure_wait_for_ssh() {
  local timeout="${1:-900}" started=$SECONDS
  require_azure_ssh_key
  while (( SECONDS - started < timeout )); do
    if ssh "${AZURE_SSH_OPTS[@]}" -o BatchMode=yes -o LogLevel=ERROR \
        "$AZURE_VM_USER@$AZURE_VM_HOST" true 2>/dev/null; then
      return 0
    fi
    sleep 5
  done
  echo "SSH did not come up within ${timeout}s; check the VM in the Azure portal (boot diagnostics)." >&2
  return 1
}

# Wait until a hostname resolves to the expected IP on two public resolvers.
azure_wait_for_dns() {
  local name="$1" expected="$2" timeout="${3:-1800}" started=$SECONDS
  local resolvers=(1.1.1.1 8.8.8.8) resolver answers ok
  while (( SECONDS - started < timeout )); do
    ok=1
    for resolver in "${resolvers[@]}"; do
      # `dig +short A` also prints the CNAME target line for a CNAME chain
      # (www -> jarvis-assist.help), so keep only IPv4 answers before comparing.
      answers="$(dig +short +time=3 +tries=1 "$name" A "@$resolver" 2>/dev/null \
        | grep -E '^[0-9]{1,3}(\.[0-9]{1,3}){3}$' | sort | tr '\n' ' ')"
      if [[ "$answers" != "$expected " ]]; then
        ok=0
        break
      fi
    done
    if (( ok == 1 )); then
      echo "DNS: $name -> $expected (1.1.1.1 + 8.8.8.8)"
      return 0
    fi
    printf '  waiting for %s -> %s (currently: %s)\n' "$name" "$expected" \
      "$(dig +short "$name" A @1.1.1.1 2>/dev/null | tr '\n' ' ')"
    sleep 10
  done
  echo "DNS did not converge to $expected within ${timeout}s." >&2
  return 1
}

# Poll the production health endpoint over HTTPS.
azure_wait_for_https() {
  local url="$1" timeout="${2:-420}" started=$SECONDS attempts=0
  while (( SECONDS - started < timeout )); do
    attempts=$((attempts + 1))
    if curl -fsS --max-time 10 -o /dev/null "$url/api/health"; then
      echo "healthy after ${attempts} attempt(s): $url/api/health"
      return 0
    fi
    sleep 2
  done
  echo "no healthy response from $url/api/health within ${timeout}s" >&2
  return 1
}

confirm() {
  local question="$1" reply=""
  printf '? %s [y/N] ' "$question"
  read -r reply || true
  [[ "$reply" =~ ^[Yy] ]]
}

# Print the active gcloud account or fail with a useful message.
require_gcloud() {
  command -v gcloud >/dev/null 2>&1 || { echo "gcloud not found (https://cloud.google.com/sdk/docs/install)." >&2; exit 1; }
  if ! gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null | grep -q .; then
    echo "No active gcloud account. Run: gcloud auth login" >&2
    exit 1
  fi
}

# GCP identity is resolved lazily: an Azure-only script must not pay for (or fail
# on) GCP Terraform reads when the operator only has Azure access.
gcp_vm_name() {
  printf '%s' "${GCP_VM_NAME:-$(gcp_tf_output vm_name || true)}" | grep . || printf 'jarvis-vm'
}

gcp_vm_zone() {
  printf '%s' "${GCP_VM_ZONE:-$(gcp_tf_output vm_zone || true)}" | grep . || printf 'us-central1-a'
}

gcp_ssh() {
  require_gcloud
  gcloud compute ssh "$(gcp_vm_name)" --zone="$(gcp_vm_zone)" --tunnel-through-iap --quiet --command="$1"
}

gcp_scp_from() {
  # gcp_scp_from <remote> <local>
  require_gcloud
  gcloud compute scp "$(gcp_vm_name):$1" "$2" --zone="$(gcp_vm_zone)" --tunnel-through-iap --quiet
}

# The GCP VM's static IP — the pre-cutover production address we roll back to.
gcp_public_ip() {
  require_gcloud
  gcloud compute instances describe "$(gcp_vm_name)" --zone="$(gcp_vm_zone)" \
    --format='get(networkInterfaces[0].accessConfigs[0].natIP)'
}
