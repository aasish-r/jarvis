#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

grep -q "Jarvis Assist" "$ROOT/AndroidManifest.xml"
grep -q 'JARVIS ASSIST' "$ROOT/src/com/jarvis/wellbeing/MainActivity.java"
grep -q "signingConfigs" "$ROOT/build.gradle"
grep -q "bundleRelease" "$ROOT/build-release.sh"
test -f "$ROOT/res/mipmap-anydpi-v26/ic_launcher.xml"
test -f "$ROOT/play-store-assets/icon-512.png"
test -f "$ROOT/../../frontend/public/privacy.html"
grep -q "Health Connect" "$ROOT/../../frontend/public/privacy.html"
