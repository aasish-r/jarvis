#!/usr/bin/env bash
# Run the manual health report on the Azure production VM.
set -euo pipefail
# shellcheck source=./azure-lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/azure-lib.sh"

azure_ssh 'sudo /opt/jarvis/health.sh'
