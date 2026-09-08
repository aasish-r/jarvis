# Jarvis Assist Android App

Native Android client for Jarvis wellbeing sync. It pairs with Jarvis, requests Usage Access, reads foreground app events, and posts them to the existing wellbeing API.

## Build

1. Make sure `ANDROID_HOME` points at an installed Android SDK with platform `android-36.1`.
2. From this directory, run:

```bash
./build.sh
```

The APK is written to `build/jarvis-wellbeing.apk`.

## Play release

Builds for Google Play are signed Android App Bundles. Copy `release.properties.example` to ignored
`release.properties`, set the upload-keystore values, then run:

```bash
./build-release.sh
```

The upload artifact is `build/outputs/bundle/release/jarvis-wellbeing-release.aab`. Enroll the app in
Play App Signing on its first upload; retain the local upload key securely because every later upload
must use it.

## Install

Use the helper script to build and install on a connected device or emulator:

```bash
./qa.sh
```

Or install manually:

```bash
adb install -r build/jarvis-wellbeing.apk
```

## Pair

1. Open Jarvis Settings and generate a wellbeing pairing code.
2. Open the app and enter:
   - your Jarvis base URL, for example `https://jarvis-assist.help`
   - the 6-character pairing code
3. Tap Pair.

The app stores the returned device token locally.

## Grant Usage Access

Tap the Usage Access button in the app and enable access for Jarvis in Android settings.

## Sync

Tap Sync Now to read usage events and post them to Jarvis.

Once paired, the app also schedules an automatic sync every 15 minutes while Android allows the job to run.

## Health Connect

After pairing, the Health Connect card can connect and sync periods, steps, workouts, and active calories. It does not request or import nutrition data. Health Connect active calories are combined with workouts logged only in Jarvis; imported Health Connect workouts are not added again. A manual sync runs after permission is granted; periodic Health Connect reads run only when Android grants the separate background-read permission. Disconnect stops later uploads on this device while already imported Jarvis history remains.

## QA

`qa.sh` builds the APK, installs it on the selected `adb` device, launches `com.jarvis.wellbeing/.MainActivity`, dumps the UI tree, captures a screenshot, and writes logs under `build/qa/`.

## Legacy setup

The Automate flow is still documented in [`../android-automate-setup.md`](../android-automate-setup.md), but it is legacy. New native-app setups should use this README instead.
