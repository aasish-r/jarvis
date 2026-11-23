#!/usr/bin/env bash
# SSH into the production VM (Azure). Staging is deploy/scripts/staging-ssh.sh.
#
#   deploy/scripts/ssh.sh                          # interactive shell
#   deploy/scripts/ssh.sh 'sudo docker ps'         # run one command
#   deploy/scripts/ssh.sh --command='sudo docker ps'
#   SSH_COMMAND='sudo docker ps' deploy/scripts/ssh.sh   # what `make ssh CMD=...` uses
#
# --command= is the gcloud-style flag the older GCP helper took; it is accepted
# here so existing runbook one-liners keep working. Other args go to ssh.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

args=()
remote="${SSH_COMMAND:-}"
for arg in "$@"; do
  case "$arg" in
    --command=*) remote="${arg#--command=}" ;;
    *) args+=("$arg") ;;
  esac
done

if [[ -n "$remote" ]]; then
  azure_ssh "${args[@]}" "$remote"
else
  azure_ssh "${args[@]}"
fi
