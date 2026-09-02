# Android Today refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make all Android check-in ratings usable, make duplicate feedback a completed state, and refresh existing Android surfaces to match Jarvis’s warm web language.

**Architecture:** Retain the native single-activity Android app and all existing device-scoped routes. Teach its tiny HTTP client to retain error status, then use that one distinction in the feedback save flow; restyle the existing programmatic view tree with local helpers and no dependencies.

**Tech Stack:** Java, Android platform widgets, `HttpURLConnection`, existing FastAPI device endpoints.

**Spec:** `docs/superpowers/specs/2026-09-02-android-today-refresh-design.md`

## Global Constraints

- Preserve today-only schedule, Snooze/Cancel, and one feedback record per slot.
- Do not add an Android dependency, backend endpoint, schema migration, or new screen.
- Use warm web tokens and 44dp minimum check-in targets.
- Run `mobile/android-wellbeing-app/qa.sh` and the repository-required backend/frontend linters before committing.

---

### Task 1: Surface duplicate feedback as completion

**Files:**
- Modify: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/TodayApi.java`
- Modify: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`
- Test: `mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java`

**Interfaces:**
- Produces: `TodayApi.HttpStatusException(int statusCode, String response)` for non-2xx device requests.
- Consumes: `TodayApi.feedback(SharedPreferences, String, String)` from `MainActivity.saveFeedback`.

- [ ] **Step 1: Write the failing test**

```java
assertEquals("Already saved", MainActivity.feedbackResultMessage(409));
assertEquals(null, MainActivity.feedbackResultMessage(500));
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd mobile/android-wellbeing-app && ./qa.sh`

Expected: FAIL because `feedbackResultMessage` does not exist.

- [ ] **Step 3: Write minimal implementation**

```java
static String feedbackResultMessage(int statusCode) {
    return statusCode == HttpURLConnection.HTTP_CONFLICT ? "Already saved" : null;
}
```

Make `TodayApi.request` throw `HttpStatusException` for non-2xx responses. In `saveFeedback`, close the check-in and show the result message for 409; otherwise retain the form and show the error.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd mobile/android-wellbeing-app && ./qa.sh`

Expected: PASS and debug APK builds.

- [ ] **Step 5: Commit**

```bash
git add mobile/android-wellbeing-app/src/com/jarvis/wellbeing/TodayApi.java mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java
git commit -m "fix: handle duplicate Android focus feedback"
```

### Task 2: Restyle existing Android Today and check-in controls

**Files:**
- Modify: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java`
- Test: `mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java`

**Interfaces:**
- Produces: `ratingRow(String, int[])` with five equal-width, 44dp minimum rating controls and selected state.
- Consumes: existing `showFocusCheckin`, `renderToday`, `pairDevice`, `syncNow`, and `saveFeedback` behavior.

- [ ] **Step 1: Write the failing test**

```java
assertEquals(5, MainActivity.ratingColumns());
assertTrue(MainActivity.ratingButtonMinHeightDp() >= 44);
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd mobile/android-wellbeing-app && ./qa.sh`

Expected: FAIL because the layout constants do not exist.

- [ ] **Step 3: Write minimal implementation**

```java
static int ratingColumns() { return 5; }
static int ratingButtonMinHeightDp() { return 44; }
```

Render ratings with equal `LinearLayout.LayoutParams(0, dp(44), 1f)`, update all five button appearances after selection, and apply the documented warm background, card border, quiet-action, primary-action, and typography hierarchy to existing setup, Today, slot, and check-in views.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd mobile/android-wellbeing-app && ./qa.sh`

Expected: PASS, APK builds, and the generated screenshot shows all rating controls.

- [ ] **Step 5: Commit**

```bash
git add mobile/android-wellbeing-app/src/com/jarvis/wellbeing/MainActivity.java mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java
git commit -m "feat: refresh Android Today interface"
```

### Task 3: Verify the supported flows and release checks

**Files:**
- Modify: `mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java` only if the tested public helpers require coverage.

**Interfaces:**
- Consumes: built APK from Tasks 1–2 and existing Android QA script.

- [ ] **Step 1: Run focused Android QA**

Run: `cd mobile/android-wellbeing-app && ./qa.sh`

Expected: unit tests pass, APK installs/launches, and screenshot/UI dump are produced.

- [ ] **Step 2: Inspect generated Android evidence**

Run: `rg -n "Focus quality|Work done|Already saved|Feedback failed" build/qa/ui.xml build/qa/logcat.txt`

Expected: check-in labels appear; no UI-thread or unhandled-feedback error is present.

- [ ] **Step 3: Run required repository linters**

Run: `cd backend && uv run ruff check . && uv run ruff format . && cd ../frontend && npm run lint`

Expected: all commands exit 0.

- [ ] **Step 4: Commit verification-only test adjustment if needed**

```bash
git add mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java
git commit -m "test: cover Android focus check-in layout"
```
