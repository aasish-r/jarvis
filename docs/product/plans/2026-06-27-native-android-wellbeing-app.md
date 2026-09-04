# Native Android Wellbeing App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a minimal native Android app that pairs with Jarvis, asks for usage-access permission, reads per-app foreground/background events, sends them to the existing wellbeing ingest API, and leaves unified web+Android reporting flowing through `summary()`.

**Architecture:** Reuse the existing `/api/wellbeing/exchange` and `/api/wellbeing/events` backend contracts. Add a tiny Java Android client under `mobile/android-wellbeing-app/` built with installed Android SDK tools, avoiding Gradle/dependency setup in this repo. Keep backend/reporting changes limited to gaps found while proving native-app compatibility.

**Tech Stack:** Java, Android SDK command-line tools, FastAPI wellbeing APIs, existing React Settings UI, pytest, vitest, adb emulator QA.

## Global Constraints

- Use existing wellbeing tables, rollups, and `summary()` boundary; do not add a parallel mobile pipeline.
- Android payloads must use `{"platform":"android","events":[{"event_type":"app_focused"|"app_blurred","app_package":"...","occurred_at":"..."}]}`.
- The app must request or route the user to Android Usage Access settings before syncing.
- No in-app titles, notification bodies, or new phone metadata beyond package name and event timestamp.
- No new frontend/backend dependencies for this feature.
- Subagents run with `gpt-5.4-mini` and medium reasoning as requested; orchestrator remains on current main session.

---

### Task 1: Native Android Client

**Files:**
- Create: `mobile/android-wellbeing-app/AndroidManifest.xml`
- Create: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`
- Create: `mobile/android-wellbeing-app/build.sh`
- Create: `mobile/android-wellbeing-app/tests/UsageEventMapperTest.java`

**Interfaces:**
- Consumes: `POST /api/wellbeing/exchange`, `POST /api/wellbeing/events`
- Produces: APK at `mobile/android-wellbeing-app/build/jarvis-wellbeing.apk`

- [ ] Write `UsageEventMapperTest.java` first to verify foreground/background event mapping, system-package filtering, ISO timestamp formatting, and batch JSON shape.
- [ ] Run the test with `javac`/`java` and confirm it fails before the mapper exists.
- [ ] Implement `MainActivity.java` with: server URL input, pairing-code input, Pair button, Usage Access button, Sync Now button, status text, SharedPreferences token storage, `UsageStatsManager.queryEvents`, JSON POST via `HttpURLConnection`.
- [ ] Implement `build.sh` using `$ANDROID_HOME/platforms/android-36.1/android.jar`, `aapt2`, `javac`, `d8`, `zipalign`, and `apksigner` debug signing if available.
- [ ] Run `mobile/android-wellbeing-app/build.sh` and confirm the APK is produced.

### Task 2: Jarvis Server And Settings Compatibility

**Files:**
- Modify: `backend/app/domains/wellbeing/router.py`
- Modify: `frontend/src/api/wellbeing.ts`
- Modify: `frontend/src/components/WellbeingPanel.tsx`
- Test: `backend/tests/domains/test_wellbeing_android.py`
- Test: `frontend/src/__tests__/WellbeingPanel.test.tsx`

**Interfaces:**
- Consumes: native app exchange and event payloads from Task 1
- Produces: Settings UI that points to the native APK/setup instead of Automate-only copy

- [ ] Write or extend tests for deleting Android tracked packages and native-app setup copy/link visibility.
- [ ] Run those tests and confirm they fail on current behavior where relevant.
- [ ] Fix the smallest compatibility gaps: Android package delete support if missing, Settings copy/link to the native app setup, and keep Automate docs as legacy.
- [ ] Run the focused backend and frontend tests.

### Task 3: Documentation And QA Script

**Files:**
- Create: `mobile/android-wellbeing-app/README.md`
- Create: `mobile/android-wellbeing-app/qa.sh`
- Modify: `mobile/android-automate-setup.md`

**Interfaces:**
- Consumes: APK/build output from Task 1
- Produces: repeatable local setup and emulator QA commands

- [ ] Document how to build, install, grant usage access, pair, and sync.
- [ ] Add `qa.sh` that builds the APK, installs it on the selected `adb` device, launches the main activity, dumps UI XML, and captures a screenshot.
- [ ] Mark Automate setup as legacy and point native-app users at the new README.
- [ ] Run `adb devices`; if an emulator/device exists, run `qa.sh`. If not, record the exact blocker and keep the script runnable.

### Task 4: Integration Verification

**Files:**
- No new production files unless a focused test reveals a real gap.

**Interfaces:**
- Consumes: Tasks 1-3
- Produces: evidence that Android and web data are unified in reporting

- [ ] Run `backend` focused wellbeing tests including Android ingest and summary.
- [ ] Run focused frontend Settings/Wellbeing tests.
- [ ] Build the APK.
- [ ] Use `adb` emulator QA to install and launch the app; capture screenshot/UI tree/logcat.
- [ ] Audit the objective: permissions prompt path, usage events captured, opens/time-spent events sent, server ingest, web+app merge through `summary()`, and unified reporting.
