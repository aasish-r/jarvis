# Jarvis Assist Android App

Native Android client for Jarvis wellbeing sync. It pairs with Jarvis, requests Usage Access, reads foreground app events, and posts them to the existing wellbeing API.

The UI is built as a **Kotlin + Jetpack Compose** app (ADR-0028). All app code is Kotlin — the wellbeing sync/Health Connect/FCM integrations were ported in #135.

## Shell (#577)

- **Two bottom tabs:** **Jarvis** (the conversation, first and the home tab) and **Home** (house icon). There is no More tab and no bell.
- **Header:** the page title (Fraunces), the device-settings avatar and, while a Focus session runs, the one chip "● Focusing mm:ss · Finish" on both tabs (read from `GET /api/mental/pause/context` when its `running` window is the `session`, the same `in_progress` block the web chip and Jarvis call running; a planned focus block that only pauses apps shows no chip; the clock counts up; it is re-read on resume, every minute, on every tab switch and whenever a chat turn settles, so a session started from Jarvis shows on the Jarvis tab at once; Finish posts `POST /api/planner/focus-sessions/{id}/finish`). No other Finish exists on the phone.
- **Device settings sheet** behind the avatar: pairing, Health Connect, sleep evidence, notifications (focus check-in reminders included), pause during focus, Open Settings on web, Log out.
- **Home screen 1 = Today:** a small "Today · Sun 13 Dec" label (the screen title is "Home"), a "Next" line from the calendar, and one list of today's tasks (`GET /api/planner/device/home-tasks`: the board's TODAY zone plus today's crossed-off rows, the same rule as web Home). A row's circle completes it in place (toast "Done · Undo") and, on a done row, reopens it via `/restore`; its ⋯ menu has Open details · Skip · Move later · Delete (a skipped row offers Restore). Delete removes the row at once with an Undo toast, no confirmation. Writes go to `/api/tasks/{id}/complete|skip|defer|restore` and `DELETE /api/tasks/{id}` with the device token. Further Home screens: views the owner added on the web (`surfaces.home`) are read with the device token from `GET /api/settings/home-screens` (`HomeScreens.parse`). With more than one screen, dots show under the header and a `HorizontalPager` swipes between Today and the added views, each rendered with the chat's generic summary card; a message action on such a card switches to the Jarvis tab, "Open on web" opens the page. A failed read leaves Today alone, with no dots.
- **Chat cards:** native cards for task lists and confirmations; every other View Component renders as one summary card built from the server's `summary` (title, figure, line, sparkline, up to 3 actions). `planner.dayPlan` is gone.
- **No "save to journal" card:** the phone does not offer to journal a reply that took no action (removed, #577). The server does not send which Capabilities a turn called, so the card fired after almost every answer; say "add this to my journal" and the Assistant uses `journal.append`.
- **Day cache:** Home and Chat share one `CachingTodaySource`; a failed read (not a `401`) serves the cached day and never writes an empty one.
- **Look A** colours (`ui/theme/Color.kt`), Fraunces for page titles only, Inter elsewhere, 16sp body text with a 12sp floor, 48dp touch targets, no dark theme.

## Project layout

Conventional Android source layout, one module:

```
src/main/
  AndroidManifest.xml
  kotlin/com/jarvis/wellbeing/     # Compose app + wellbeing sync/Health Connect/FCM
  res/                             # drawables, fonts, values
src/test/kotlin/                   # JVM unit tests
src/androidTest/kotlin/            # Compose UI tests
```

Theme tokens follow look A (revamp #570, G1): ground `#f7f4ee`, cards on the rail colour `#f1ece2`, ink `#1f1c18`, one umber accent `#8a5a1f`, gold `#c89b63` as a fill only. Fraunces and Inter are bundled as OFL TTFs under `src/main/res/font/` — see [`FONT_LICENSES.md`](FONT_LICENSES.md).

## Build & test

1. Make sure `ANDROID_HOME` points at an installed Android SDK with platform `android-36.1`, and use JDK 17+.
2. From this directory, run:

```bash
./build.sh
```

The APK is written to `build/jarvis-wellbeing.apk`. `build.sh` downloads Gradle 8.11.1 into the gitignored `.gradle/` on first use; every later command reuses it.

### Unit tests

`src/test/kotlin` holds JVM unit tests. Room tests run on Robolectric, so no device or emulator is needed:

```bash
.gradle/gradle-8.11.1/bin/gradle -p . testDebugUnitTest
```

Run `./build.sh` once first if `.gradle/gradle-8.11.1` does not exist yet.

### Instrumented tests

`src/androidTest/kotlin` holds Compose UI tests that require a connected device or a running emulator:

```bash
.gradle/gradle-8.11.1/bin/gradle -p . connectedDebugAndroidTest
```

## Play release

Builds for Google Play are signed Android App Bundles. Copy `release.properties.example` to ignored
`release.properties`, set the upload-keystore values, then run:

```bash
./build-release.sh
```

The upload artifact is `build/outputs/bundle/release/jarvis-wellbeing-release.aab`. Enroll the app in
Play App Signing on its first upload; retain the local upload key securely because every later upload
must use it.

## Distribute (Firebase App Distribution)

Firebase App Distribution is the current install channel: free, no Play review, and testers get in-app update prompts.

One-time owner setup (already done for this project):

1. `npx --yes firebase-tools login` and select the `jarvis-495510` project, or rely on gcloud ADC — `distribute.sh` picks it up automatically.
2. Enable the Firebase App Testers API: https://console.cloud.google.com/apis/library/firebaseapptesters.googleapis.com?project=jarvis-495510
3. Manage testers with the CLI, for example:
   `npx --yes firebase-tools appdistribution:testers:add --group-alias jarvis-testers someone@example.com`

Then ship a build locally:

```bash
./distribute.sh "Release notes for this build"
```

It signs a release APK (`assembleRelease`) and uploads it to group `jarvis-testers`. Override the target app or group with
`FIREBASE_APP_ID` / `FIREBASE_TESTER_GROUPS`, and the version with `JARVIS_VERSION_NAME` / `JARVIS_VERSION_CODE`:

```bash
JARVIS_VERSION_NAME=1.2.0 JARVIS_VERSION_CODE=42 ./distribute.sh "notes"
```

### CI release

Pushing a release tag like `v1.2.0` runs `.github/workflows/android-release.yml`, which builds, signs, and distributes to
`jarvis-testers` and derives `versionName` from the tag. The same tag also deploys the web app (`deploy-prod.yml`), so one
tag ships both surfaces. Run it manually from the Actions tab (`workflow_dispatch`) to pass
custom release notes or a different group. CI authenticates through the existing GCP Workload Identity Federation setup and
signs with the `ANDROID_*` secrets.

Tester onboarding:

1. Open the invitation email on the Android device and sign in with Google.
2. Install the app, reopen it, and choose Yes when asked to enable update alerts.
3. Later builds appear as an in-app Update prompt.

Update checks are best-effort: a device without an invite, or with the App Testers API disabled, still runs the app normally.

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
2. Open the app's **More** tab and enter:
   - your Jarvis base URL, for example `https://jarvis-assist.help`
   - the 6-character pairing code
3. Tap Pair.

The app stores the returned device token locally. The **More** tab shows the server URL and
pairing status; **Unpair** clears the stored token (already-imported Jarvis history remains).

## Grant Usage Access

Tap the Usage Access button in the app and enable access for Jarvis in Android settings.

## Sync

Tap Sync Now to read usage events and post them to Jarvis.

Once paired, the app also schedules an automatic sync every 15 minutes while Android allows the job to run.

## Health Connect

The **More** tab's Health Connect card shows the sync status, the data types being read, and
actions to connect, sync, disconnect, and grant background access. After pairing, the card can
connect and sync periods, steps, workouts, active calories, and (optionally) sleep sessions. It does not request or import nutrition data. Health Connect active calories are combined with workouts logged only in Jarvis; imported Health Connect workouts are not added again. A manual sync runs after permission is granted. When the device supports it, connecting also requests the separate background-read permission; until it is granted the card shows `Automatic sync is off. Allow background access.`, and the `Allow background access` action reopens the Health Connect permission screen. Once granted, the automatic sync starts importing without opening the app. Disconnect stops later uploads on this device while already imported Jarvis history remains.

Sleep is an optional data type: denying `READ_SLEEP` keeps steps/workouts/periods/calories
syncing and the card shows the sleep row as `—`. The separate **Sleep evidence** card explains
and requests it.

## Sleep evidence

The **Sleep evidence** card is off by default; nothing is read, derived, or uploaded until the
toggle is switched on. When on, the app derives when the user slept from two sources and keeps the
result on the phone for 14 days:

- **Health Connect sleep sessions** (start/end, stage minutes, originating app/watch) — the strong
  source, and honest when there is no data.
- **Device activity transitions** from the existing Usage Access: screen interactive/non-interactive,
  keyguard, and power events, plus app foreground/background as a fallback. The longest quiet
  stretch inside the night window is the phone-activity fallback at low/medium confidence.

Only derived windows and session summaries sync to Jarvis — never a raw activity stream. A nightly
window always carries its source and confidence, and a night with no evidence produces no window
rather than a fabricated one. Turning the toggle off stops collection and deletes the on-device
evidence.

## Notifications

The **More** tab has local toggles for push notifications, focus reminders, and task due
alerts. They persist in the app's shared preferences and need no network or pairing.

FCM taps deep-link to the matching screen (#139): `slot_lead` / `slot_start` open the Today
tab, `task_due` / `task_reminder` open the Today tab, and `focus_checkin` opens the
full-screen focus check-in. The routing uses the backend `url` deep-link carried on the
notification, so a reminder does not just land on the default Chat tab.

## Pause during focus

While a focus block is running (a planned focus block's window, or a focus session the owner
started), opening a tracked app shows a pause over it within about a second (#557). **Outside
a focus window nothing pauses and nothing is asked**; the usage sync records app time as before.

- **Which block.** Where windows overlap the phone follows the server's rule: a live focus
  session wins, else the latest-started planned block. So the card and the posted
  `time_block_id` name the block the server records. A session shows no minutes left (it has
  no end yet; the server sends `minutes_left: null`).
- **What it shows.** The block's title, the minutes left, this week's change (the Weekly
  review behaviour), "What pulled you here?" with a free-text field and voice input (the system
  speech recognizer), up to three one-tap shortcuts made from the owner's own recent answers,
  `Back to <block>` (goes home) and `Skip and open`.
- **After an answer.** Jarvis's one next step (a headline and one sentence), `Back to it`
  (goes home), `Split '<task>' into steps` when the reply offers it (opens the web planner) and
  `Open <app> for 5 min`. If the reply fails or is slow there is no reply line, and the app still
  opens. A shortcut tap answers in one tap. A pause still up when its window ends closes
  without recording anything.
- **It never blocks.** Skip and "Open for 5 min" let the app open for the server's
  `open_minutes` (5) without pausing again; after that it can pause again. Leaving the app while
  asked counts as back to work. Every outcome is posted to `POST /api/mental/pause`
  (`back` | `skip` | `answered`), best effort with no offline queue.
- **Which apps pause.** Only tracked apps the server marks `pauses` (pause on, and not marked as
  work). That is set in Jarvis Settings on the web; the phone has no list of its own.
- **Deciding offline.** The phone caches `GET /api/mental/pause/context` (today's focus windows,
  the change, the shortcuts and the tracked apps) in its prefs and decides from the cache, so
  the pause never waits on the network. Opening and leaving the app, every FCM push (including
  the silent `focus_window` push), the 15-minute sync, boot, app updates and an alarm refresh
  the cache and start the watcher. The alarm is set 15 minutes before the next cached window
  (or at its start once that lead has begun), and not at all while the pause can't run on the
  phone.
- **The watcher is cheap.** `FocusPauseService` is a foreground service (type `specialUse`,
  with a quiet "Focus until …" notification) that runs only from up to 15 minutes before a cached
  window until it ends. During a window it reads the foreground app from Usage Access every half
  second (every 3 seconds with the screen off), and refreshes the context every 5 minutes so a
  session finished on the web stops pausing.
- **Permissions.** Usage access (to see which app is opened) and Display over other apps (to
  draw the pause). `MainActivity` with action `com.jarvis.wellbeing.action.FOCUS_PAUSE_SETUP`
  shows a plain rationale screen with a button for each.
- **The card.** It sits at the bottom of a full-screen overlay window that Android does not
  resize for the keyboard, so the card pads for the keyboard itself (`imePadding`) and the
  question, the answer and Send stay above it. The scrim swallows taps with a gesture, not a
  click target, so TalkBack (and the UI tests) reach each part of the card on its own.
- **Android's start rules.** Android 12+ starts a foreground service only at allowed moments.
  The app opening or closing and boot are allowed; a high-priority FCM push is too. On Android
  15+ an inexact alarm is not, so the window alarm may not start the watcher there by itself.

Code: `FocusPause.kt` (the cache, the window and decision rules, the wire format),
`FocusPauseApi.kt` (device-token client), `FocusPauseService.kt` (scheduler, watcher service,
watch loop, overlay window, voice trampoline) and `ui/FocusPauseOverlay.kt` (the card, its
session and the rationale screen). Tests: `src/test/.../FocusPauseTest.kt` (JVM) and
`src/androidTest/.../FocusPauseOverlayTest.kt` (on a device: the real watcher and overlay with a
fake context and API; it grants this app overlay and usage access with `appops` and uses the
Jarvis app itself as the stand-in tracked app, so no other app is touched). Run it with the phone
unlocked; a failing test saves `files/qa/557/fail-<test>.png` and logs its semantics trees under
the `JarvisPauseTest` tag.

## Today

The Today tab is the phone's day surface. It loads `GET /api/planner/device/today` (Now /
Upcoming) and `GET /api/planner/device/tasks`, whose additive `{tasks, quotas}` envelope
carries the tasks the day still owes plus the period's quota cards (#279). Sections, in
order: Now, Upcoming, **On repeat**, Tasks due.

- **On repeat** renders one warm card per quota ("3 times a week, any day"): the title, the
  server's single progress line (`1 of 3 this week · 2 left`), the quiet cadence line, and
  one **Log it** gesture. The copy comes from the server (`progress_label` /
  `cadence_label`), so the phone and the web board cannot word the same quota differently.
  A met quota leaves the list, exactly like the board; the week line on the web still
  states it. The label is cadence language, not "Habits": the glossary reserves Habit for a
  goal-linked recurring task, and this list also carries a standalone quota.
- **Log it** posts `POST /api/planner/device/quota/{series_id}/log` and then reloads the
  day. It is **network-only**, like *+ Add task*: disabled offline or on a cached day, with
  no offline queue (ADR-0031 keeps the cache read-only). The log itself is one ordinary
  done task with the series link and the target snapshot, so it also appears in the day's
  completed tasks and the goal's effort — there is no second record.
- A quota card carries no percentage, streak, red state or retry button.

## Offline cache

The recent Conversation transcript and today's schedule are cached read-only in Room (ADR-0031).
A successful device-token fetch refreshes the cache; when the network is unavailable the last
cached messages and today's schedule are served instead of a blank screen. Every new action —
sending a message, completing a slot, adding a task, logging a quota — still needs the network:
the app disables sending with a quiet inline notice rather than failing a turn, and there is no
offline send queue or optimistic local write. Quota cards are live derived state and are never
cached: an offline day shows the cached slots and tasks with no On repeat section. The cache
refreshes automatically when the device reconnects.

## Coaching

The phone is the day client for coaching (#190/#191/#200): the bell is the
agenda, a check-back is the atomic item, and Today is the day surface. There is
no coaching tab or page, and no notification posts yet (bell-only).

- **Bell.** The header's bell is shared by Chat, Today and More and is backed by
  one shell-level read (`GET /api/conversation`'s `pending_suggestions`), so the
  three tabs cannot disagree. Coaching items sort check-back > candidate > offer
  > everything else, then newest; a coaching card shows `Resolve` / `Not now`
  and ordinary suggestions keep Approve/×. `Done` is one tap only when the
  server's `one_tap_done` allows it; `Dropped` opens the eight-reason sheet
  (§5.11 order, no default, backing out writes nothing). A reason is an optional
  suggestion, not a requirement.
- **Seeded conversation.** Tapping a check-back card opens Chat and asks
  `POST /api/conversation/coaching/check-backs/{id}/seed` for the coach's
  persisted question. Re-tapping is idempotent; while a turn streams at most one
  seed is held ("Opening when this reply finishes") and the turn is never
  cancelled. A 409 refreshes the bell and drops the card. The app never composes
  the question itself.
- **Money items.** `finance_renewal` ("Renewal") and `finance_review` ("Money") are
  opened, never approved: the card shows `Open` only (a body tap does the same) and
  calls `POST /api/conversation/suggestions/{id}/open`, then Chat reloads the thread
  to show the seeded Pane; 409/404 drops the card. A push whose url carries
  `?suggestion=<id>` (kind `finance_renewal`) routes to Chat and opens that item the
  same way. `finance_statement_password` is filtered out of the bell: it is answered
  in Money settings on the web, and a password never goes through chat.
- **Resolve card.** Under the seeded message, `Done` / `Dropped` write
  `POST /api/coaching/resolve`. A drop may carry one of the eight reasons or
  none; the reason's one-line next step appears with `Talk it through` / `Later`.
  Nothing is marked resolved before the server ACK, and the resolved line is
  rendered from the item the server returns. There is no `moved` outcome: moving
  a block is a plan edit, not a resolution.
- **Today.** A coaching block sits under PageHead and above Now: the day line
  (a row, no card, hidden at zero, `free` dropped and "as of HH:mm" after 15
  minutes, hidden after two hours), the items still needing a decision with the
  same `Done` / `Dropped` actions, then a digest row whose sheet answers at most
  three observations. A failed read falls back to the same local day's snapshot
  with a quiet note; another day's snapshot is never shown.
- **More.** A read-only Coaching section shows what the coach may read, the push
  level and the method set. Consent is edited on the web only, through
  `Manage on the web`.

Device routes used: `GET /api/conversation`,
`POST /api/conversation/coaching/check-backs/{id}/seed`,
`POST /api/coaching/resolve`, `POST /api/coaching/check-backs/{id}/skip`,
`POST /api/coaching/digest/{id}/answer`, `GET /api/coaching/device/today` and
`GET /api/coaching/device/preferences`.

## QA

`qa.sh` builds the APK, installs it on the selected `adb` device, launches `com.jarvis.wellbeing/.MainActivity`, dumps the UI tree, captures a screenshot, and writes logs under `build/qa/`.

## Legacy setup

The Automate flow is still documented in [`../android-automate-setup.md`](../android-automate-setup.md), but it is legacy. New native-app setups should use this README instead.
