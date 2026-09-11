#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
GRADLE_VERSION=8.11.1
GRADLE_HOME="$ROOT_DIR/.gradle/gradle-$GRADLE_VERSION"
GRADLE_BIN="${GRADLE_BIN:-$GRADLE_HOME/bin/gradle}"
APP_ID="${FIREBASE_APP_ID:-1:367922209032:android:669eb458a224ccd3deccbd}"
GROUP="${FIREBASE_TESTER_GROUPS:-jarvis-testers}"
APK="$ROOT_DIR/build/outputs/apk/release/jarvis-wellbeing-release.apk"

if [[ -z "${FIREBASE_TOKEN:-}" && -z "${GOOGLE_APPLICATION_CREDENTIALS:-}" && -f "$HOME/.config/gcloud/application_default_credentials.json" ]]; then
  export GOOGLE_APPLICATION_CREDENTIALS="$HOME/.config/gcloud/application_default_credentials.json"
  export GOOGLE_CLOUD_QUOTA_PROJECT="${GOOGLE_CLOUD_QUOTA_PROJECT:-jarvis-495510}"
fi

if [[ ! -f "$ROOT_DIR/release.properties" && -z "${JARVIS_RELEASE_STORE_FILE:-}" ]]; then
  echo "Create release.properties from release.properties.example or set JARVIS_RELEASE_* variables." >&2
  exit 1
fi

if [[ -z "${JARVIS_RELEASE_STORE_PASSWORD:-}" ]] && command -v security >/dev/null; then
  JARVIS_RELEASE_STORE_PASSWORD="$(security find-generic-password -s 'Jarvis Assist Play' -a upload-keystore-password -w || true)"
  export JARVIS_RELEASE_STORE_PASSWORD
fi
if [[ -z "${JARVIS_RELEASE_KEY_PASSWORD:-}" ]] && command -v security >/dev/null; then
  JARVIS_RELEASE_KEY_PASSWORD="$(security find-generic-password -s 'Jarvis Assist Play' -a upload-keystore-password -w || true)"
  export JARVIS_RELEASE_KEY_PASSWORD
fi

if [[ ! -x "$GRADLE_BIN" ]]; then
  if [[ "$GRADLE_BIN" != "$GRADLE_HOME/bin/gradle" ]]; then
    echo "GRADLE_BIN is not executable: $GRADLE_BIN" >&2
    exit 1
  fi
  mkdir -p "$ROOT_DIR/.gradle"
  curl -fsSL "https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip" -o "$ROOT_DIR/.gradle/gradle.zip"
  unzip -q "$ROOT_DIR/.gradle/gradle.zip" -d "$ROOT_DIR/.gradle"
  rm "$ROOT_DIR/.gradle/gradle.zip"
fi

"$GRADLE_BIN" -p "$ROOT_DIR" assembleRelease

if [[ ! -f "$APK" ]]; then
  echo "missing signed release APK: $APK" >&2
  exit 1
fi

RELEASE_NOTES="${1:-Jarvis Assist release $(date '+%Y-%m-%d %H:%M')}"

npx --yes firebase-tools appdistribution:distribute "$APK" \
  --app "$APP_ID" \
  --groups "$GROUP" \
  --release-notes "$RELEASE_NOTES"

echo "Distributed $APK to group '$GROUP'"
