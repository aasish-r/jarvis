#!/usr/bin/env bash
# Builds the T13 debug APK: seed + web app (Vite), Capacitor sync, Gradle assembleDebug.
# Needs JDK 21 (Capacitor 9 / AGP 9) and an Android SDK with platform android-37.
set -euo pipefail
SHELL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
export JAVA_HOME="${JAVA_HOME_21:-$HOME/.local/jdk-21}"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
cd "$SHELL_DIR"
[ -f android/local.properties ] || echo "sdk.dir=$ANDROID_HOME" > android/local.properties
npm run -s build
npx cap sync android
(cd android && ./gradlew --no-daemon -q assembleDebug testDebugUnitTest)
ls -l android/app/build/outputs/apk/debug/app-debug.apk
