#!/usr/bin/env bash
# One-time: let GitHub Actions deploy to the Azure VM without SSH or stored
# credentials.
#
# The production VM's NSG allows port 22 only from the operator's IP, so CI
# cannot SSH in. Instead the deploy-prod workflow authenticates to Azure with a
# short-lived OIDC token and runs `azure-remote-deploy.sh` through VM Run
# Command (an Azure control-plane action, no inbound connectivity).
#
# This script creates/reuses:
#   - a Microsoft Entra app `jarvis-github-deploy` with federated credentials
#     for this repo's `production` environment and for `main` (so tag and
#     workflow_dispatch deploys both work),
#   - a `Virtual Machine Contributor` role assignment on the resource group,
#   - the production-environment GitHub variables the workflow reads.
# It never creates a client secret: nothing long-lived is stored.
#
# Usage (requires `az login` + `gh auth login`):
#   deploy/scripts/azure-github-oidc-setup.sh
#   GITHUB_REPO=owner/repo deploy/scripts/azure-github-oidc-setup.sh
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

APP_NAME="${APP_NAME:-jarvis-github-deploy}"
GITHUB_REPO="${GITHUB_REPO:-aasish-r/jarvis}"

command -v az >/dev/null 2>&1 || { echo "az not found; install the Azure CLI first" >&2; exit 1; }
command -v gh >/dev/null 2>&1 || { echo "gh not found; install/auth the GitHub CLI first" >&2; exit 1; }
az account show >/dev/null 2>&1 || { echo "Not logged in: run az login" >&2; exit 1; }
gh auth status >/dev/null 2>&1 || { echo "GitHub CLI not authenticated: run gh auth login" >&2; exit 1; }

resource_group="$(azure_tf_output resource_group)"
vm_name="$(azure_tf_output vm_name)"
subscription_id="$(az account show --query id -o tsv)"
tenant_id="$(az account show --query tenantId -o tsv)"

echo "==> Entra app for GitHub OIDC"
app_id="$(az ad app list --display-name "$APP_NAME" --query '[0].appId' -o tsv 2>/dev/null || true)"
if [[ -z "$app_id" ]]; then
  app_id="$(az ad app create --display-name "$APP_NAME" --query appId -o tsv)"
  echo "    created ${APP_NAME} (${app_id})"
else
  echo "    reusing ${APP_NAME} (${app_id})"
fi
az ad sp show --id "$app_id" >/dev/null 2>&1 || az ad sp create --id "$app_id" >/dev/null

echo "==> Federated credentials (production environment only)"
existing_subjects="$(az ad app federated-credential list --id "$app_id" --query '[].subject' -o tsv 2>/dev/null || true)"
# Only the production environment may log in: a branch subject would let any job
# on main take this role.
for subject in "repo:${GITHUB_REPO}:environment:production"; do
  credential_name="github-$(printf '%s' "$subject" | tr '/:' '--')"
  if grep -Fxq "$subject" <<<"$existing_subjects"; then
    echo "    exists: ${subject}"
  else
    az ad app federated-credential create --id "$app_id" --parameters "{
      \"name\": \"${credential_name}\",
      \"issuer\": \"https://token.actions.githubusercontent.com\",
      \"subject\": \"${subject}\",
      \"audiences\": [\"api://AzureADTokenExchange\"]
    }" >/dev/null
    echo "    created: ${subject}"
  fi
done

echo "==> Role assignment: Virtual Machine Contributor on ${resource_group}"
scope="/subscriptions/${subscription_id}/resourceGroups/${resource_group}"
az role assignment create --assignee "$app_id" --role "Virtual Machine Contributor" --scope "$scope" >/dev/null 2>&1 \
  && echo "    granted" || echo "    already present"

echo "==> GitHub production environment variables"
gh variable set AZURE_CLIENT_ID --env production --body "$app_id"
gh variable set AZURE_TENANT_ID --env production --body "$tenant_id"
gh variable set AZURE_SUBSCRIPTION_ID --env production --body "$subscription_id"
gh variable set AZURE_RESOURCE_GROUP --env production --body "$resource_group"
gh variable set AZURE_VM_NAME --env production --body "$vm_name"

# The old SSH-based CI path (and its deploy key) is no longer used; remove the
# secret if a previous wizard run stored one.
gh secret delete AZURE_SSH_KEY --env production >/dev/null 2>&1 || true

cat <<EOF

OIDC deploy setup complete.
  app:               ${APP_NAME} (${app_id})
  resource group:    ${resource_group}
  VM:                ${vm_name}
  GitHub vars:       AZURE_CLIENT_ID / AZURE_TENANT_ID / AZURE_SUBSCRIPTION_ID /
                     AZURE_RESOURCE_GROUP / AZURE_VM_NAME (environment: production)

CI now deploys with VM Run Command (no inbound SSH). Manual SSH still works from
your IP via 'make azure-ssh'.
EOF
