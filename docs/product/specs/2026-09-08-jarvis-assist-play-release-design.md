# Jarvis Assist Google Play release — Design

## Intent

Publish the existing native companion as **Jarvis Assist** without changing its supported product surface: device pairing, usage sync, Today schedule, notifications, focus check-in, and opt-in Health Connect import.

## Release identity

- Store name and Android label: `Jarvis Assist`.
- Keep application ID `com.jarvis.wellbeing`; it already matches Firebase and backend device pairing.
- Use the approved original teal-and-midnight assistant-core icon. It is an abstract mark, not Iron Man, Marvel, JARVIS, or Arc Reactor artwork.

## Technical approach

1. Add an Android adaptive launcher icon plus a 512px Play icon derived from the approved artwork.
2. Add a `release` build type that reads an upload-keystore path, alias, and passwords from an ignored `release.properties` file or environment variables. Debug builds stay unchanged; no signing material enters git.
3. Build `bundleRelease` as the uploadable `.aab` artifact.
4. Publish a static `/privacy.html` page from the existing frontend deployment. It describes device-pairing, usage activity, notification token, and optional Health Connect data accurately, with a support contact and deletion-request route.
5. Keep Play listing copy and release instructions beside Android assets so Console entry is repeatable.

## Policy boundary

Health Connect is voluntary and limited to periods, steps, workouts, active calories, and optional background reads. Store declarations must select activity/fitness and period tracking, explain the direct user benefit of each permission, and never make medical claims. Usage Access and notification permission are requested only for their explicit companion functions.

## Non-goals

- No Android Planner editing, account creation, payments, ads, or health diagnosis.
- No package-ID/Firebase migration.
- No keystore password committed to the repository.
- No production rollout until the signed release has passed testing and Play Console policy forms are completed.

## Acceptance criteria

- App shows `Jarvis Assist` and its approved icon after installation.
- `bundleRelease` produces a signed `.aab` only with local signing credentials.
- The repository includes upload instructions, policy-ready listing copy, a public-path privacy page, and a generated icon asset.
- Debug QA and release bundle verification pass before any Console upload.
