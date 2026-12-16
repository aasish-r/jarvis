#!/usr/bin/env bash
# T13 on-device measurement (Pixel 7). One command:
#   spikes/phone-shell/scripts/measure-on-device.sh [-s SERIAL] [--build]
# Installs the debug APK over adb and runs the benchmark screen twice:
#   1. cold: app data cleared (new device: Keystore provisioning, initial sync, cold queries)
#   2. warm: second launch (cache already on disk, AMK from Keystore)
# Results come back through logcat (T13RESULT chunks, tag Capacitor/Console), with the app's
# files/t13-result.json as a fallback, and land in spikes/phone-shell/results/. Numbers only.
# Optional: T13_PROXY=https://jarvis-spike-chat.<acct>.workers.dev T13_TOKEN=<spike token> also runs one
# real turn through the deployed proxy (real Claude once its ANTHROPIC_API_KEY secret is set).
set -euo pipefail
SHELL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APK="$SHELL_DIR/android/app/build/outputs/apk/debug/app-debug.apk"
PKG=com.jarvis.spike.phoneshell
ADB=(adb)
BUILD=0
while [ $# -gt 0 ]; do
  case "$1" in
    -s) ADB=(adb -s "$2"); shift 2 ;;
    --build) BUILD=1; shift ;;
    *) echo "usage: $0 [-s SERIAL] [--build]" >&2; exit 2 ;;
  esac
done
if [ "$BUILD" = 1 ] || [ ! -f "$APK" ]; then "$SHELL_DIR/scripts/build-apk.sh"; fi

"${ADB[@]}" get-state >/dev/null || { echo "no device (adb get-state failed)" >&2; exit 1; }
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$SHELL_DIR/results/device-$STAMP"
mkdir -p "$SHELL_DIR/results"
{
  echo "{"
  echo "  \"model\": \"$("${ADB[@]}" shell getprop ro.product.model | tr -d '\r')\","
  echo "  \"android\": \"$("${ADB[@]}" shell getprop ro.build.version.release | tr -d '\r')\","
  echo "  \"webview\": \"$("${ADB[@]}" shell dumpsys webviewupdate | grep -m1 'Current WebView package' | sed 's/.*(//; s/).*//' | tr -d '\r')\","
  echo "  \"stamp\": \"$STAMP\""
  echo "}"
} > "$OUT-device.json"
echo "device: $(tr -d '\n' < "$OUT-device.json")"

"${ADB[@]}" install -r "$APK" >/dev/null
echo "installed $(basename "$APK")"

run() { # label reset clear
  local label=$1 reset=$2 clear=$3 log="$OUT-$1.logcat"
  "${ADB[@]}" shell am force-stop "$PKG"
  if [ "$clear" = 1 ]; then "${ADB[@]}" shell pm clear "$PKG" >/dev/null; else "${ADB[@]}" shell run-as "$PKG" rm -f files/t13-result.json || true; fi
  "${ADB[@]}" logcat -c
  local extra=()
  if [ -n "${T13_PROXY:-}" ]; then extra=(--es proxy "$T13_PROXY" --es token "${T13_TOKEN:-}"); fi
  "${ADB[@]}" shell am start -W -n "$PKG/.MainActivity" --ez bench true --ez reset "$reset" "${extra[@]}" | tr -d '\r' | grep -E "TotalTime|WaitTime" > "$OUT-$label.launch.txt" || true
  echo "[$label] launched ($(tr '\n' ' ' < "$OUT-$label.launch.txt")); waiting for T13DONE (max 600 s)"
  local deadline=$((SECONDS + 600))
  : > "$log"
  while [ $SECONDS -lt $deadline ]; do
    "${ADB[@]}" logcat -d -v raw 2>/dev/null | grep -E "T13RESULT|T13DONE" > "$log" || true
    grep -q "T13DONE" "$log" && break
    sleep 3
  done
  # Reassemble "T13RESULT i/n <chunk>" lines in order.
  node -e '
    const fs = require("fs");
    const lines = fs.readFileSync(process.argv[1], "utf8").split("\n");
    const parts = new Map(); let n = 0;
    for (const l of lines) { const m = /T13RESULT (\d+)\/(\d+) (.*)$/.exec(l); if (m) { parts.set(+m[1], m[3]); n = +m[2]; } }
    if (!n || parts.size !== n) process.exit(3);
    const json = [...Array(n)].map((_, i) => parts.get(i + 1)).join("");
    fs.writeFileSync(process.argv[2], JSON.stringify(JSON.parse(json), null, 2) + "\n");
  ' "$log" "$OUT-$label.json" || {
    echo "[$label] logcat incomplete; reading files/t13-result.json"
    "${ADB[@]}" exec-out run-as "$PKG" cat files/t13-result.json > "$OUT-$label.json"
  }
  echo "[$label] -> $OUT-$label.json"
}

run cold true 1
run warm false 0
"${ADB[@]}" shell am force-stop "$PKG"
node "$SHELL_DIR/scripts/summarize.mjs" "$OUT-cold.json" "$OUT-warm.json" | tee "$OUT-summary.txt"
