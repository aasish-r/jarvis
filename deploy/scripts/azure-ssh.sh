#!/usr/bin/env bash
# SSH into the Azure production VM. Extra args are passed through to ssh.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

azure_ssh "$@"
