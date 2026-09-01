#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
GRADLE_VERSION=8.10.2
GRADLE_HOME="$ROOT_DIR/.gradle/gradle-$GRADLE_VERSION"

if [[ ! -x "$GRADLE_HOME/bin/gradle" ]]; then
  mkdir -p "$ROOT_DIR/.gradle"
  curl -fsSL "https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip" -o "$ROOT_DIR/.gradle/gradle.zip"
  unzip -q "$ROOT_DIR/.gradle/gradle.zip" -d "$ROOT_DIR/.gradle"
  rm "$ROOT_DIR/.gradle/gradle.zip"
fi

"$GRADLE_HOME/bin/gradle" -p "$ROOT_DIR" assembleDebug
cp "$ROOT_DIR/build/outputs/apk/debug/jarvis-wellbeing-debug.apk" "$ROOT_DIR/build/jarvis-wellbeing.apk"
echo "$ROOT_DIR/build/jarvis-wellbeing.apk"
