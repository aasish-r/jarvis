#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="$ROOT/build"
QA_DIR="$BUILD_DIR/qa"
APK="$BUILD_DIR/jarvis-wellbeing.apk"
ADB_BIN="${ADB:-adb}"
SERIAL="${1:-${ADB_SERIAL:-${ANDROID_SERIAL:-}}}"
ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"

if [[ ! -x "$ROOT/build.sh" ]]; then
  echo "missing $ROOT/build.sh" >&2
  exit 1
fi

"$ROOT/build.sh"
mkdir -p "$QA_DIR"

if [[ ! -f "$APK" ]]; then
  echo "missing APK: $APK" >&2
  exit 1
fi

DEXDUMP="$ANDROID_HOME/build-tools/36.1.0/dexdump"
"$DEXDUMP" "$ROOT/build/outputs/apk/debug/jarvis-wellbeing-debug.apk" > "$QA_DIR/dexdump.txt"
if ! grep -q 'JarvisMessagingService' "$QA_DIR/dexdump.txt"; then
  echo "APK is missing JarvisMessagingService" >&2
  exit 1
fi

DEVICES=()
while IFS= read -r serial; do
  DEVICES+=("$serial")
done < <("$ADB_BIN" devices | awk 'NR > 1 && $2 == "device" { print $1 }')

if [[ -z "$SERIAL" ]]; then
  if [[ ${#DEVICES[@]} -eq 1 ]]; then
    SERIAL="${DEVICES[0]}"
  else
    echo "set ADB_SERIAL or pass a serial as the first argument" >&2
    if [[ ${#DEVICES[@]} -eq 0 ]]; then
      echo "connected devices: none" >&2
    else
      printf 'connected devices:\n%s\n' "${DEVICES[@]}" >&2
    fi
    exit 1
  fi
fi

if ! printf '%s\n' "${DEVICES[@]}" | grep -Fxq "$SERIAL"; then
  echo "device not found: $SERIAL" >&2
  exit 1
fi

printf '%s\n' "${DEVICES[@]}" > "$QA_DIR/devices.txt"
"$ADB_BIN" -s "$SERIAL" install -r "$APK" | tee "$QA_DIR/install.txt"
"$ADB_BIN" -s "$SERIAL" shell am start -n com.jarvis.wellbeing/.MainActivity | tee "$QA_DIR/launch.txt"
sleep 2
"$ADB_BIN" -s "$SERIAL" exec-out uiautomator dump /dev/tty > "$QA_DIR/ui.xml"
"$ADB_BIN" -s "$SERIAL" exec-out screencap -p > "$QA_DIR/screenshot.png"
"$ADB_BIN" -s "$SERIAL" logcat -d > "$QA_DIR/logcat.txt"
