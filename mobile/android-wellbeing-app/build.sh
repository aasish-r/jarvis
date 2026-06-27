#!/usr/bin/env bash
set -eu

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD_DIR="$ROOT_DIR/build"
SRC_DIR="$ROOT_DIR/src"
RES_DIR="$ROOT_DIR/res"
MANIFEST="$ROOT_DIR/AndroidManifest.xml"
ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
ANDROID_JAR="$ANDROID_HOME/platforms/android-36.1/android.jar"
BUILD_TOOLS="$ANDROID_HOME/build-tools/36.1.0"
AAPT2="$BUILD_TOOLS/aapt2"
D8="$BUILD_TOOLS/d8"
ZIPALIGN="$BUILD_TOOLS/zipalign"
APKSIGNER="$BUILD_TOOLS/apksigner"
KEYSTORE="${ANDROID_DEBUG_KEYSTORE:-$HOME/.android/debug.keystore}"
CLASSES_DIR="$BUILD_DIR/classes"
CLASSES_JAR="$BUILD_DIR/classes.jar"
DEX_DIR="$BUILD_DIR/dex"
GEN_DIR="$BUILD_DIR/gen"
COMPILED_RES="$BUILD_DIR/resources.zip"
UNSIGNED_APK="$BUILD_DIR/jarvis-wellbeing-unsigned.apk"
ALIGNED_APK="$BUILD_DIR/jarvis-wellbeing-aligned.apk"
FINAL_APK="$BUILD_DIR/jarvis-wellbeing.apk"

rm -rf "$BUILD_DIR"
mkdir -p "$CLASSES_DIR" "$DEX_DIR" "$GEN_DIR"

javac -source 8 -target 8 -cp "$ANDROID_JAR" -d "$CLASSES_DIR" $(find "$SRC_DIR" -name '*.java' | sort)

jar --create --file "$CLASSES_JAR" -C "$CLASSES_DIR" .

"$D8" --lib "$ANDROID_JAR" --output "$DEX_DIR" "$CLASSES_JAR"

if [ -d "$RES_DIR" ]; then
  "$AAPT2" compile --dir "$RES_DIR" -o "$COMPILED_RES"
fi

"$AAPT2" link \
  --manifest "$MANIFEST" \
  -I "$ANDROID_JAR" \
  --min-sdk-version 26 \
  --target-sdk-version 36 \
  --version-code 1 \
  --version-name 1.0 \
  ${COMPILED_RES:+"$COMPILED_RES"} \
  -o "$UNSIGNED_APK"

zip -qj "$UNSIGNED_APK" "$DEX_DIR/classes.dex"
"$ZIPALIGN" -f 4 "$UNSIGNED_APK" "$ALIGNED_APK"

if [ ! -f "$KEYSTORE" ]; then
  mkdir -p "$(dirname "$KEYSTORE")"
  keytool -genkeypair -v \
    -keystore "$KEYSTORE" \
    -storepass android \
    -keypass android \
    -alias androiddebugkey \
    -dname "CN=Android Debug,O=Android,C=US" \
    -validity 10000 \
    -keyalg RSA \
    -keysize 2048 >/dev/null 2>&1
fi

"$APKSIGNER" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:android \
  --key-pass pass:android \
  --out "$FINAL_APK" \
  "$ALIGNED_APK"

echo "$FINAL_APK"
