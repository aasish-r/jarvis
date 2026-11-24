#!/usr/bin/env bash
# Shared helpers for the Azure production scripts. Source this file; do not run it.
#
# Connection details come from the Terraform outputs in deploy/azure when the
# (local) state is on this machine, otherwise from the Azure CLI (`az login`)
# plus the deploy/azure/variables.tf defaults. Values can be overridden with
# AZURE_VM_HOST / AZURE_VM_USER / AZURE_SSH_KEY (e.g. for a rollback VM).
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

azure_tf_output_quiet() {
  terraform -chdir="$AZURE_TFDIR" output -raw "$1" 2>/dev/null | grep . || return 1
}

# The string default of a variable in deploy/azure/variables.tf. Used when the
# Terraform state is not on this machine (it is local state, kept on whichever
# laptop applied it), so the scripts still derive names from one source.
azure_tf_var_default() {
  awk -v name="$1" '
    $0 ~ "^variable \"" name "\"" { inside = 1; next }
    inside && /^}/ { exit }
    inside && $1 == "default" { sub(/^[^=]*= *"/, ""); sub(/".*$/, ""); print; exit }
  ' "$AZURE_TFDIR/variables.tf"
}

# Without local state, ask Azure for the static IP by the names the stack gives
# it (rg-/pip-<project>-<environment>, see deploy/azure/network.tf).
azure_cli_public_ip() {
  command -v az >/dev/null 2>&1 || return 1
  local prefix
  prefix="$(azure_tf_var_default project)-$(azure_tf_var_default environment)"
  az network public-ip show \
    --resource-group "${AZURE_RESOURCE_GROUP:-rg-$prefix}" \
    --name "${AZURE_PUBLIC_IP_NAME:-pip-$prefix}" \
    --query ipAddress -o tsv 2>/dev/null | tr -d '\r' | grep .
}

# Last resort when there is no Terraform state and `az` is missing or not logged
# in (the tenant can block `az login`): the production domain's A record points
# at the VM's static IP. Uses whichever resolver the machine has.
AZURE_PROD_DOMAIN="${AZURE_PROD_DOMAIN:-jarvis-assist.help}"
azure_dns_public_ip() {
  local ip=""
  local ipv4='^[0-9]{1,3}(\.[0-9]{1,3}){3}$'
  if command -v getent >/dev/null 2>&1; then
    ip="$(getent ahostsv4 "$AZURE_PROD_DOMAIN" 2>/dev/null | awk '{print $1; exit}')" || ip=""
  fi
  if [[ ! "$ip" =~ $ipv4 ]] && command -v dig >/dev/null 2>&1; then
    ip="$(dig +short +time=3 +tries=1 "$AZURE_PROD_DOMAIN" A 2>/dev/null | grep -E "$ipv4" | head -n1)" || ip=""
  fi
  if [[ ! "$ip" =~ $ipv4 ]] && command -v python3 >/dev/null 2>&1; then
    ip="$(python3 -I -c 'import socket,sys; print(socket.gethostbyname(sys.argv[1]))' "$AZURE_PROD_DOMAIN" 2>/dev/null)" || ip=""
  fi
  [[ "$ip" =~ $ipv4 ]] || return 1
  echo "azure-lib: no Terraform output and no working 'az'; using DNS fallback ($AZURE_PROD_DOMAIN -> $ip)." >&2
  printf '%s' "$ip"
}

# Resolve connection details eagerly so a missing/unapplied stack produces one
# clear message instead of a confusing blank-host failure later. Order: explicit
# env var, Terraform output, the Azure CLI, then a DNS lookup of the production
# domain. User and key default from variables.tf.
if [[ -z "${AZURE_VM_HOST:-}" ]]; then
  if ! AZURE_VM_HOST="$(azure_tf_output_quiet public_ip || azure_cli_public_ip || azure_dns_public_ip)"; then
    echo "Cannot find the Azure production VM: no Terraform output in deploy/azure, 'az network public-ip show' failed, and $AZURE_PROD_DOMAIN did not resolve." >&2
    echo "Run 'az login' (or 'make azure-init && make azure-apply' on the machine with the state), or set AZURE_VM_HOST/AZURE_VM_USER/AZURE_SSH_KEY." >&2
    exit 1
  fi
fi
if [[ -z "${AZURE_VM_USER:-}" ]]; then
  AZURE_VM_USER="$(azure_tf_output_quiet ssh_user || azure_tf_var_default admin_username)"
fi
if [[ -z "${AZURE_SSH_KEY:-}" ]]; then
  AZURE_SSH_KEY="$(azure_tf_output_quiet ssh_public_key_path || azure_tf_var_default ssh_public_key_path)"
fi
AZURE_SSH_KEY="${AZURE_SSH_KEY/#\~/$HOME}"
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
