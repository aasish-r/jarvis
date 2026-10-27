#!/usr/bin/env bash
# Preflight checks for the Azure production stack. No cloud resources are
# created; with --register it only flips resource-provider registrations on
# (free) and with --quota it prints the exact quota request links.
#
# Used by the setup wizard and safe to run by hand at any time:
#   deploy/scripts/azure-preflight.sh            # report only
#   deploy/scripts/azure-preflight.sh --register # also register needed providers
#
# Checks, in order:
#   1. local tooling (az, terraform, curl, jq)
#   2. az login + active subscription (state must be Enabled; a free account is
#      disabled at day 30 unless upgraded to pay-as-you-go)
#   3. Microsoft.Compute / Microsoft.Network / Microsoft.Storage registered
#   4. the Basv2 vCPU quota is positive — a brand-new free subscription commonly
#      starts at 0 for this family, which is the most likely first apply failure
#   5. the VM size is offered in the chosen region
set -euo pipefail

LOCATION="${LOCATION:-southindia}"
VM_SIZE="${VM_SIZE:-Standard_B2ats_v2}"
PROVIDERS=(Microsoft.Compute Microsoft.Network Microsoft.Storage)
FAIL=0

say()  { printf '== %s\n' "$*"; }
ok()   { printf '   \033[32mok\033[0m   %s\n' "$*"; }
warn() { printf '   \033[33mwarn\033[0m %s\n' "$*"; }
bad()  { printf '   \033[31mFAIL\033[0m %s\n' "$*"; FAIL=1; }

say "1. local tooling"
for cmd in az terraform curl jq; do
  if command -v "$cmd" >/dev/null 2>&1; then ok "$cmd"; else bad "$cmd not found (brew install $cmd / see runbook)"; fi
done
(( FAIL == 0 )) || { echo; echo "Install the missing tools first." >&2; exit 1; }

say "2. azure login + subscription"
if ! az account show -o json >/dev/null 2>&1; then
  bad "not logged in — run: az login"
  exit 1
fi
account="$(az account show -o json)"
sub_name="$(jq -r '.name' <<<"$account")"
sub_id="$(jq -r '.id' <<<"$account")"
sub_state="$(jq -r '.state' <<<"$account")"
ok "subscription: ${sub_name} (${sub_id}), state=${sub_state}"
if [[ "$sub_state" != "Enabled" ]]; then
  bad "subscription is '${sub_state}', not Enabled. A free account is disabled at day 30 unless upgraded: Azure portal → Subscriptions → <subscription> → Upgrade to pay-as-you-go (the 12-month free services continue)."
fi

say "3. resource providers"
for provider in "${PROVIDERS[@]}"; do
  state="$(az provider show --namespace "$provider" --query registrationState -o tsv 2>/dev/null || echo Unknown)"
  if [[ "$state" == "Registered" ]]; then
    ok "$provider"
  elif [[ "${1:-}" == "--register" ]]; then
    warn "$provider is $state; registering (free, takes ~1 min)..."
    az provider register --namespace "$provider" --wait >/dev/null
    ok "$provider registered"
  else
    bad "$provider is $state. Re-run with --register, or: az provider register --namespace $provider"
  fi
done

say "4. vCPU quota in ${LOCATION} (Basv2 family)"
usage="$(az vm list-usage --location "$LOCATION" -o json 2>/dev/null || true)"
if [[ -z "$usage" ]]; then
  bad "could not read az vm list-usage for ${LOCATION}"
else
  total_limit="$(jq -r '[.[] | select(.localName == "Total Regional vCPUs")][0].limit // "?"' <<<"$usage")"
  total_used="$(jq -r '[.[] | select(.localName == "Total Regional vCPUs")][0].currentValue // "?"' <<<"$usage")"
  # localName has spaces ("Standard Basv2 Family vCPUs"), so pull the three
  # fields with separate jq queries; `read` on a tab-joined string split them
  # wrongly and made a healthy quota look like a blocker.
  bas_name="$(jq -r '[.[] | select(.localName | test("Basv2"; "i"))][0].localName // empty' <<<"$usage")"
  bas_used="$(jq -r '[.[] | select(.localName | test("Basv2"; "i"))][0].currentValue // empty' <<<"$usage")"
  bas_limit="$(jq -r '[.[] | select(.localName | test("Basv2"; "i"))][0].limit // empty' <<<"$usage")"
  if [[ -z "$bas_name" ]]; then
    warn "no Basv2-family quota row found for ${LOCATION}; the size may not be offered there"
  else
    if [[ "$bas_limit" =~ ^[0-9]+$ ]] && (( bas_limit >= 2 )); then
      ok "${bas_name}: ${bas_used}/${bas_limit} vCPUs"
    else
      bad "${bas_name}: ${bas_used}/${bas_limit} vCPUs — a B2ats_v2 needs 2."
      cat <<'EOF'
        Request the quota in the portal (free, usually approved within minutes):
          Azure portal → Subscriptions → Usage + quotas → Compute → select
          location + "Standard Basv2 Family vCPUs" → Request quota → 2 vCPUs.
        Or fall back to Standard_B1s by setting VM_SIZE=Standard_B1s in
        deploy/azure/terraform.tfvars (vm_size = "Standard_B1s"); it needs only
        1 vCPU from the Bsv1 family, but has 1 GiB RAM as well.
EOF
    fi
  fi
  if [[ "$total_limit" =~ ^[0-9]+$ ]]; then
    if (( total_limit >= 2 )); then
      ok "Total Regional vCPUs: ${total_used}/${total_limit}"
    else
      bad "Total Regional vCPUs quota is ${total_limit}; request at least 2."
    fi
  else
    warn "could not read Total Regional vCPUs"
  fi
fi

say "5. VM size offered in ${LOCATION}"
if az vm list-skus --location "$LOCATION" --size "$VM_SIZE" -o tsv --query '[0].name' 2>/dev/null | grep -q "$VM_SIZE"; then
  ok "$VM_SIZE is offered in ${LOCATION}"
else
  bad "$VM_SIZE was not found in ${LOCATION} (check 'az vm list-skus --location $LOCATION --size $VM_SIZE -o table')"
fi

echo
if (( FAIL == 0 )); then
  echo "Preflight passed. Next: make azure-init && make azure-plan"
else
  echo "Preflight found blocking problems above; fix them before terraform apply." >&2
  exit 1
fi
