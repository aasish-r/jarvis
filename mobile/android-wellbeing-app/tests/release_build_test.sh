#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

grep -q "Jarvis Assist" "$ROOT/src/main/AndroidManifest.xml"
grep -q "JarvisBottomBar" "$ROOT/src/main/kotlin/com/jarvis/wellbeing/ui/nav/JarvisBottomBar.kt"
grep -q "JarvisApp" "$ROOT/src/main/kotlin/com/jarvis/wellbeing/ui/JarvisApp.kt"
grep -q "signingConfigs" "$ROOT/build.gradle"
grep -q "bundleRelease" "$ROOT/build-release.sh"
test -f "$ROOT/src/main/res/mipmap-anydpi-v26/ic_launcher.xml"
test -f "$ROOT/play-store-assets/icon-512.png"
test -f "$ROOT/../../frontend/public/privacy.html"
grep -q "Health Connect" "$ROOT/../../frontend/public/privacy.html"
