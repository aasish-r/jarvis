#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ ! -f "$ROOT_DIR/release.properties" && -z "${JARVIS_RELEASE_STORE_FILE:-}" ]]; then
  echo "Create release.properties from release.properties.example or set JARVIS_RELEASE_* variables." >&2
  exit 1
fi

if [[ -z "${JARVIS_RELEASE_STORE_PASSWORD:-}" ]] && command -v security >/dev/null; then
  JARVIS_RELEASE_STORE_PASSWORD="$(security find-generic-password -s 'Jarvis Assist Play' -a upload-keystore-password -w)"
  export JARVIS_RELEASE_STORE_PASSWORD
fi
if [[ -z "${JARVIS_RELEASE_KEY_PASSWORD:-}" ]] && command -v security >/dev/null; then
  JARVIS_RELEASE_KEY_PASSWORD="$(security find-generic-password -s 'Jarvis Assist Play' -a upload-keystore-password -w)"
  export JARVIS_RELEASE_KEY_PASSWORD
fi

"$ROOT_DIR/.gradle/gradle-8.11.1/bin/gradle" -p "$ROOT_DIR" bundleRelease
echo "$ROOT_DIR/build/outputs/bundle/release/jarvis-wellbeing-release.aab"
