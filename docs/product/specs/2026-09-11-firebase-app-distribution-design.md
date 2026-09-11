# Jarvis Assist Firebase App Distribution — Design

## Intent

Give Jarvis Assist a free, no-review install channel for a trusted tester group, with in-app update prompts so testers stay current without re-downloading from email.

## Product flow

1. **Developer** runs `./distribute.sh`. It runs `assembleRelease`, producing a release APK signed with the upload keystore, then uploads it to Firebase App Distribution for app `com.jarvis.wellbeing` in project `jarvis-495510` and posts release notes to group `jarvis-testers`.
2. **Firebase** emails every member of the group an invitation (first build) or a new-build notice (later builds).
3. **Tester** opens the invite on their Android device, signs in with a Google account, and installs the APK.
4. **Tester** reopens the app; the App Distribution SDK checks for a newer build and shows an in-app `Update` / `Later` dialog. Tapping `Update` downloads and installs the new build.

## User flow (in-app)

- The app gains no new screen. On `onCreate`, after Firebase is initialized, it calls `FirebaseAppDistribution.getInstance().updateIfNewReleaseAvailable()`.
- First run prompts the tester to enable alerts (one-time Google sign-in) using the SDK's prebuilt dialog.
- When a newer build exists, the SDK shows its prebuilt alert; because we distribute an APK, it downloads in the background and prompts the tester to install.
- If the tester is offline, not signed in, or already current, the check fails silently — it must never block or crash the app.

## Technical approach

1. Add `com.google.firebase:firebase-appdistribution` (via the existing Firebase BOM) to `build.gradle`. This is the full tester SDK, which includes self-update behaviour; it is acceptable only because App Distribution is the sole channel. Revisit with a build variant if Play returns.
2. In `MainActivity`, initialize `FirebaseApp` and call `updateIfNewReleaseAvailable`, wrapped in a defensive try/catch so a missing API enablement or an unavailable updater cannot affect normal use.
3. Add `distribute.sh` that builds a signed release APK and uploads it with `npx firebase-tools appdistribution:distribute`.
4. Add a root `.firebaserc` pinning project `jarvis-495510` so the CLI needs no `--project`.
5. Document the one-time console setup and tester onboarding in the app `README.md`.

## Non-goals

- No Google Play coexistence or product flavors; App Distribution is the only channel for now.
- No custom update UI; the SDK's prebuilt dialogs are used.
- No package-ID, Firebase-project, or backend API changes.
- No signing material, tester emails, or CI tokens committed to git.

## Validation and error handling

- Update checks are best-effort: wrap `FirebaseApp` init and `updateIfNewReleaseAvailable` so any failure (API not enabled, sign-in cancelled, network down) is logged and ignored.
- `distribute.sh` fails fast if the release artifact is missing, signing credentials are absent, or the tester group argument is empty.
- The upload fails closed if the developer is not authenticated to Firebase.

## One-time owner setup (external, not in repo)

1. Install/authenticate: `npx firebase-tools login`.
2. Enable **Firebase App Testers API** in the `jarvis-495510` Google Cloud project (required by the SDK's in-app alerts).
3. In the Firebase console → App Distribution → Testers &amp; Groups, create group `jarvis-testers` and add tester emails.

## Acceptance criteria

- `./distribute.sh` builds a signed release APK and uploads it to group `jarvis-testers` in project `jarvis-495510`.
- A test device that accepted the invite can install the build and, after a newer upload, sees the in-app update prompt and installs the update from it.
- On a device with no invite, or when the App Testers API is disabled, the app still launches and functions normally (no crash, no blocking dialog).
- `cd backend && uv run ruff check .` is unaffected; the Android debug build (`./build.sh`) still succeeds.
- No keystore, password, tester email, or service-account secret is added to git.
