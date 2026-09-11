# Jarvis Assist Firebase App Distribution — Plan

## Goal

Ship signed Jarvis Assist builds to a Firebase App Distribution tester group and add in-app update prompts.

## Tasks

1. **SDK + update check** — add `implementation 'com.google.firebase:firebase-appdistribution'` to `mobile/android-wellbeing-app/build.gradle`; in `MainActivity.onCreate`, initialize `FirebaseApp` and call `FirebaseAppDistribution.updateIfNewReleaseAvailable` behind a guarded helper. Verify `./build.sh` still compiles.
2. **Distribute script** — add `mobile/android-wellbeing-app/distribute.sh`: validate signing credentials, run `assembleRelease`, resolve the signed APK path, and upload via `npx firebase-tools appdistribution:distribute` with `--app`, `--groups`, and `--release-notes` (overridable by env/args).
3. **Project pin** — add root `.firebaserc` with `jarvis-495510` as the default project.
4. **Docs** — extend the app `README.md` with a "Distribute (Firebase App Distribution)" section covering owner console setup, tester onboarding, and the update prompt.
5. **Checks** — run `./build.sh` (compile), shell-check `distribute.sh`, and confirm no secrets are staged.

## Files

- `mobile/android-wellbeing-app/build.gradle`
- `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`
- `mobile/android-wellbeing-app/distribute.sh` (new)
- `mobile/android-wellbeing-app/README.md`
- `.firebaserc` (new)
- `docs/product/specs/2026-09-11-firebase-app-distribution-design.md`
- `docs/product/plans/2026-09-11-firebase-app-distribution.md`
- `docs/product/mockups/2026-09-11-firebase-app-distribution-flow-mockup.html`

## Dependencies

- Firebase project `jarvis-495510`, app `1:367922209032:android:669eb458a224ccd3deccbd` (already present in `google-services.json`).
- App Testers API enabled + `jarvis-testers` group created (owner, external).
- Local `release.properties` and upload keystore (present, gitignored).

## Verification

- `./build.sh` compiles the app with the new SDK.
- `bash -n distribute.sh` passes; a real run reaches the Firebase upload step.
- Debug install via `./qa.sh` still launches without an update prompt on a non-tester device.
- `git status` shows no keystore, `release.properties`, or tester addresses.

## Commit boundaries

1. Design artifacts (this spec, plan, mockup).
2. SDK + update check, then distribute script + `.firebaserc` + README.

## Handoff

Owner performs the one-time console setup, adds testers, then runs `./distribute.sh` and confirms a test device installs and later receives the update prompt.
