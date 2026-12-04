package com.jarvis.wellbeing

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.jarvis.wellbeing.FocusPause.Choice
import com.jarvis.wellbeing.FocusPause.Decision
import com.jarvis.wellbeing.FocusPause.Quiet
import com.jarvis.wellbeing.ui.FocusPausePhase
import com.jarvis.wellbeing.ui.FocusPauseSession
import java.io.IOException
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

private const val OWN = "com.jarvis.wellbeing"
private const val INSTAGRAM = "com.instagram.android"
private const val SLACK = "com.slack"
private const val YOUTUBE = "com.google.android.youtube"
private const val CHROME = "com.android.chrome"

private fun ms(iso: String): Long = FocusPause.parseInstantMs(iso)!!

/** A context body shaped like `GET /api/mental/pause/context` (T1's contract). */
private fun contextJson(
    running: String? = null,
    windows: List<String> = emptyList(),
    change: String? = "Phone stays in the other room after lunch",
    shortcuts: List<String> = listOf("not sure how to start", "bored", "a message"),
    openMinutes: Int = 5,
): String {
    val shortcutJson = shortcuts.joinToString(",") { "\"$it\"" }
    val changeJson = change?.let { "\"$it\"" } ?: "null"
    return """
        {
          "now": "2026-12-04T10:15:00Z",
          "running": ${running ?: "null"},
          "minutes_left": ${if (running != null) 45 else "null"},
          "windows": [${windows.joinToString(",")}],
          "change": $changeJson,
          "shortcuts": [$shortcutJson],
          "tracked": [
            {"id": "t1", "kind": "android", "domain": null, "app_package": "$INSTAGRAM", "label": "Instagram", "pauses": true},
            {"id": "t2", "kind": "android", "domain": null, "app_package": "$SLACK", "label": "Slack", "pauses": false},
            {"id": "t3", "kind": "android", "domain": null, "app_package": "$YOUTUBE", "label": "YouTube", "pauses": false},
            {"id": "t4", "kind": "web", "domain": "reddit.com", "app_package": null, "label": "Reddit", "pauses": true}
          ],
          "open_minutes": $openMinutes
        }
    """.trimIndent()
}

private fun window(
    id: String,
    start: String,
    end: String,
    title: String = "Deep work: API redesign",
    source: String = "planned",
) = """{"time_block_id": "$id", "title": "$title", "starts_at": "$start", "ends_at": "$end", "source": "$source"}"""

private val morning = window("b1", "2026-12-04T10:00:00Z", "2026-12-04T11:00:00Z")
private val afternoon = window("b2", "2026-12-04T14:00:00Z", "2026-12-04T15:30:00Z", title = "Write the brief")

class FocusPauseTest {
    private val context = FocusPause.parseContext(contextJson(running = morning, windows = listOf(morning, afternoon)))
    private val inBlock = ms("2026-12-04T10:15:00Z")
    private val betweenBlocks = ms("2026-12-04T12:00:00Z")

    // --- The context ----------------------------------------------------------

    @Test
    fun parseFoldsTheRunningWindowIntoTodaysWindowsAndKeepsAndroidAppsOnly() {
        assertEquals(listOf("b1", "b2"), context.windows.map { it.timeBlockId })
        assertEquals("Deep work: API redesign", context.windows[0].title)
        assertEquals(listOf(INSTAGRAM, SLACK, YOUTUBE), context.tracked.map { it.packageName })
        assertEquals(listOf(true, false, false), context.tracked.map { it.pauses })
        assertEquals("Phone stays in the other room after lunch", context.change)
        assertEquals(5, context.openMinutes)
    }

    @Test
    fun aSessionStartedLiveIsAWindowEvenWhenTodaysListOmitsIt() {
        val session = window("s1", "2026-12-04T16:02:00Z", "2026-12-04T17:02:00Z", "Focus", "session")
        val parsed = FocusPause.parseContext(contextJson(running = session))
        assertEquals(listOf("s1"), parsed.windows.map { it.timeBlockId })
        assertEquals("session", parsed.windows.single().source)
    }

    @Test
    fun shortcutsAreAtMostThreeDistinctLabels() {
        val parsed = FocusPause.parseContext(
            contextJson(shortcuts = listOf("bored", "bored", "tired", "a message", "habit")),
        )
        assertEquals(listOf("bored", "tired", "a message"), parsed.shortcuts)
    }

    @Test
    fun aNullShortcutIsNotTheWordNull() {
        val json = contextJson(shortcuts = listOf("bored")).replace("\"shortcuts\": [\"bored\"]", "\"shortcuts\": [null, \"bored\"]")
        assertTrue(json.contains("[null, \"bored\"]"))
        assertEquals(listOf("bored"), FocusPause.parseContext(json).shortcuts)
    }

    @Test
    fun aMissingChangeOrOpenMinutesFallsBackQuietly() {
        val parsed = FocusPause.parseContext(contextJson(change = null, openMinutes = 0))
        assertNull(parsed.change)
        assertEquals(FocusPause.DEFAULT_OPEN_MINUTES, parsed.openMinutes)
    }

    @Test
    fun instantsReadOffsetsAndBareUtc() {
        assertEquals(ms("2026-12-04T10:00:00Z"), FocusPause.parseInstantMs("2026-12-04T15:30:00+05:30"))
        assertEquals(ms("2026-12-04T10:00:00Z"), FocusPause.parseInstantMs("2026-12-04T10:00:00"))
        assertEquals(ms("2026-12-04T10:00:00.250Z"), FocusPause.parseInstantMs("2026-12-04T10:00:00.250000+00:00"))
        assertNull(FocusPause.parseInstantMs("soon"))
        assertNull(FocusPause.parseInstantMs(null))
    }

    // --- Windows ----------------------------------------------------------------

    @Test
    fun aWindowRunsFromItsStartUpToButNotIncludingItsEnd() {
        assertEquals("b1", FocusPause.activeWindow(context, ms("2026-12-04T10:00:00Z"))?.timeBlockId)
        assertEquals("b1", FocusPause.activeWindow(context, ms("2026-12-04T10:59:59Z"))?.timeBlockId)
        assertNull(FocusPause.activeWindow(context, ms("2026-12-04T11:00:00Z")))
        assertNull(FocusPause.activeWindow(context, ms("2026-12-04T09:59:59Z")))
        assertNull(FocusPause.activeWindow(null, inBlock))
    }

    @Test
    fun overlappingWindowsPickTheServersWindow() {
        val early = window("p1", "2026-12-04T10:00:00Z", "2026-12-04T12:00:00Z", title = "Long block")
        val late = window("p2", "2026-12-04T10:30:00Z", "2026-12-04T11:30:00Z", title = "Inner block")
        val planned = FocusPause.parseContext(contextJson(windows = listOf(early, late)))
        // The latest-started planned block, as mental/pause.py `_running` picks it.
        assertEquals("p2", FocusPause.activeWindow(planned, ms("2026-12-04T10:45:00Z"))?.timeBlockId)
        assertEquals("p1", FocusPause.activeWindow(planned, ms("2026-12-04T10:15:00Z"))?.timeBlockId)

        val session = window("s1", "2026-12-04T09:50:00Z", "2026-12-04T11:50:00Z", "Focus", "session")
        val withSession = FocusPause.parseContext(contextJson(running = session, windows = listOf(session, early, late)))
        // A live session wins over any planned block.
        assertEquals("s1", FocusPause.activeWindow(withSession, ms("2026-12-04T10:45:00Z"))?.timeBlockId)
        val decision = FocusPause.decide(withSession, ms("2026-12-04T10:45:00Z"), INSTAGRAM, emptyMap(), OWN)
        assertEquals("s1", (decision as Decision.Pause).window.timeBlockId)
    }

    @Test
    fun aFocusSessionShowsNoCountdown() {
        val session = window("s1", "2026-12-04T10:00:00Z", "2026-12-04T11:00:00Z", "Focus", "session")
        val parsed = FocusPause.parseContext(contextJson(running = session))
        val decision = FocusPause.decide(parsed, inBlock, INSTAGRAM, emptyMap(), OWN) as Decision.Pause
        assertNull(decision.minutesLeft)
        assertEquals("IN FOCUS", FocusPause.eyebrow(decision.minutesLeft))
        assertEquals("IN FOCUS \u00b7 45 MIN LEFT", FocusPause.eyebrow(45))
    }

    @Test
    fun theAlarmIsAlwaysInTheFutureAndNoneWhenThePauseCannotRun() {
        // Well before the next window: wake the watcher 15 minutes early.
        assertEquals(ms("2026-12-04T13:45:00Z"), FocusPause.alarmAt(context, betweenBlocks, ready = true))
        // Inside the lead: a fallback at the window's start, never "now" again.
        val inLead = ms("2026-12-04T13:50:00Z")
        val at = FocusPause.alarmAt(context, inLead, ready = true)
        assertEquals(ms("2026-12-04T14:00:00Z"), at)
        assertTrue(at!! > inLead)
        // Not ready (unpaired, or no overlay or usage access): no alarm at all.
        assertNull(FocusPause.alarmAt(context, betweenBlocks, ready = false))
        // No window left today: no alarm.
        assertNull(FocusPause.alarmAt(context, ms("2026-12-04T16:00:00Z"), ready = true))
    }

    @Test
    fun minutesLeftRoundUpAndNeverGoNegative() {
        val block = context.windows[0]
        assertEquals(45, FocusPause.minutesLeft(block, inBlock))
        assertEquals(1, FocusPause.minutesLeft(block, ms("2026-12-04T10:59:30Z")))
        assertEquals(0, FocusPause.minutesLeft(block, ms("2026-12-04T11:30:00Z")))
    }

    @Test
    fun theWatcherOnlyRunsAroundWindows() {
        assertEquals(FocusPause.Mode.WATCH, FocusPause.mode(context, inBlock))
        assertEquals(FocusPause.Mode.IDLE, FocusPause.mode(context, betweenBlocks))
        assertEquals(FocusPause.Mode.ARM, FocusPause.mode(context, ms("2026-12-04T13:50:00Z")))
        assertEquals(FocusPause.Mode.IDLE, FocusPause.mode(context, ms("2026-12-04T16:00:00Z")))
        assertEquals(FocusPause.Mode.IDLE, FocusPause.mode(null, inBlock))
        assertEquals("b2", FocusPause.nextWindow(context, betweenBlocks)?.timeBlockId)
        assertNull(FocusPause.nextWindow(context, ms("2026-12-04T16:00:00Z")))
    }

    // --- The decision -------------------------------------------------------------

    private fun decide(at: Long, pkg: String?, grants: Map<String, Long> = emptyMap()) =
        FocusPause.decide(context, at, pkg, grants, OWN)

    @Test
    fun aTrackedAppPausesDuringAFocusWindow() {
        val decision = decide(inBlock, INSTAGRAM) as Decision.Pause
        assertEquals("b1", decision.window.timeBlockId)
        assertEquals("Instagram", decision.app.label)
        assertEquals(45, decision.minutesLeft)
    }

    @Test
    fun nothingPausesOutsideAFocusWindowWhateverTheApp() {
        assertEquals(Decision.Stay(Quiet.NO_WINDOW), decide(betweenBlocks, INSTAGRAM))
        assertEquals(Decision.Stay(Quiet.NO_WINDOW), decide(ms("2026-12-04T09:00:00Z"), INSTAGRAM))
        assertEquals(Decision.Stay(Quiet.NO_WINDOW), decide(ms("2026-12-04T23:00:00Z"), INSTAGRAM))
        assertEquals(Decision.Stay(Quiet.NO_CONTEXT), FocusPause.decide(null, inBlock, INSTAGRAM, emptyMap(), OWN))
    }

    @Test
    fun anAppWithThePauseOffOrMarkedAsWorkNeverPauses() {
        // The server folds pause_enabled=false and category professional into pauses=false.
        assertEquals(Decision.Stay(Quiet.PAUSE_OFF), decide(inBlock, SLACK))
        assertEquals(Decision.Stay(Quiet.PAUSE_OFF), decide(inBlock, YOUTUBE))
    }

    @Test
    fun untrackedAppsJarvisItselfAndNoForegroundNeverPause() {
        assertEquals(Decision.Stay(Quiet.NOT_TRACKED), decide(inBlock, CHROME))
        assertEquals(Decision.Stay(Quiet.OWN_APP), decide(inBlock, OWN))
        assertEquals(Decision.Stay(Quiet.NO_APP), decide(inBlock, null))
    }

    @Test
    fun anAppOpenedThroughThePauseStaysOpenForItsMinutesThenPausesAgain() {
        val grants = FocusPause.grantOpen(emptyMap(), INSTAGRAM, inBlock, 5)
        assertEquals(Decision.Stay(Quiet.OPEN), decide(inBlock + 4 * 60_000L, INSTAGRAM, grants))
        assertTrue(decide(inBlock + 5 * 60_000L, INSTAGRAM, grants) is Decision.Pause)
    }

    @Test
    fun grantingOpenDropsExpiredGrants() {
        val old = mapOf(YOUTUBE to inBlock - 1)
        val next = FocusPause.grantOpen(old, INSTAGRAM, inBlock, 5)
        assertEquals(mapOf(INSTAGRAM to inBlock + 5 * 60_000L), next)
    }

    // --- The watcher ----------------------------------------------------------------

    @Test
    fun openingATrackedAppShowsOnePauseAndLeavingItClosesIt() {
        val watcher = FocusPause.Watcher(OWN)
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock, CHROME, emptyMap()))
        val show = watcher.tick(context, inBlock + 500, INSTAGRAM, emptyMap())
        assertTrue(show is FocusPause.Step.Show)
        // Still in Instagram behind the pause: no second pause.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 1_000, INSTAGRAM, emptyMap()))
        // Jarvis's own trampoline in front (voice) does not count as leaving.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 1_500, OWN, emptyMap()))
        assertEquals(
            FocusPause.Step.Dismiss(INSTAGRAM),
            watcher.tick(context, inBlock + 2_000, "com.google.android.apps.nexuslauncher", emptyMap()),
        )
        assertNull(watcher.showingPackage)
    }

    @Test
    fun theVoiceRecognizerInFrontDoesNotCloseThePause() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.voiceStarted()
        assertEquals(
            FocusPause.Step.Nothing,
            watcher.tick(context, inBlock + 500, "com.google.android.googlequicksearchbox", emptyMap()),
        )
        assertEquals(INSTAGRAM, watcher.showingPackage)
    }

    @Test
    fun theWatcherNeverPausesOutsideAWindow() {
        val watcher = FocusPause.Watcher(OWN)
        listOf(betweenBlocks, betweenBlocks + 500, betweenBlocks + 1_000).forEach { at ->
            assertEquals(FocusPause.Step.Nothing, watcher.tick(context, at, INSTAGRAM, emptyMap()))
        }
    }

    @Test
    fun afterAChoiceTheAppCanPauseAgainUnlessOpened() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.closed()
        val grants = FocusPause.grantOpen(emptyMap(), INSTAGRAM, inBlock, 5)
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 1_000, INSTAGRAM, grants))
        assertTrue(watcher.tick(context, inBlock + 6 * 60_000L, INSTAGRAM, grants) is FocusPause.Step.Show)
    }

    @Test
    fun afterGoingHomeALateUsageEventDoesNotReShowThePause() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.closed(leftApp = true, nowMs = inBlock)
        // The launcher's resume has not been read yet: Instagram still looks in front.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 500, INSTAGRAM, emptyMap()))
        // Seen at home, then opening Instagram again is a new pull and pauses.
        assertEquals(
            FocusPause.Step.Nothing,
            watcher.tick(context, inBlock + 1_000, "com.google.android.apps.nexuslauncher", emptyMap()),
        )
        assertTrue(watcher.tick(context, inBlock + 9_000, INSTAGRAM, emptyMap()) is FocusPause.Step.Show)
    }

    @Test
    fun aFailedLaunchHomeNeverBecomesABypass() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.closed(leftApp = true, nowMs = inBlock)
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 2_000, INSTAGRAM, emptyMap()))
        // Still in Instagram after the grace: going home did not happen, so it pauses again.
        val again = watcher.tick(context, inBlock + FocusPause.LEAVE_GRACE_MS, INSTAGRAM, emptyMap())
        assertTrue(again is FocusPause.Step.Show)
    }

    @Test
    fun withoutALaunchThereIsNoGraceAtAll() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.closed(leftApp = false, nowMs = inBlock)
        assertTrue(watcher.tick(context, inBlock + 500, INSTAGRAM, emptyMap()) is FocusPause.Step.Show)
    }

    @Test
    fun aPauseStillUpWhenTheWindowEndsClosesWithoutAnOutcome() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, ms("2026-12-04T10:59:00Z"), INSTAGRAM, emptyMap())
        assertEquals(
            FocusPause.Step.Expire(INSTAGRAM),
            watcher.tick(context, ms("2026-12-04T11:00:00Z"), INSTAGRAM, emptyMap()),
        )
        assertNull(watcher.showingPackage)
        // And nothing pauses after it.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, ms("2026-12-04T11:00:01Z"), INSTAGRAM, emptyMap()))
    }

    @Test
    fun theWindowEndingDuringVoiceAlsoClosesThePause() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, ms("2026-12-04T10:59:00Z"), INSTAGRAM, emptyMap())
        watcher.voiceStarted()
        assertEquals(
            FocusPause.Step.Expire(INSTAGRAM),
            watcher.tick(context, ms("2026-12-04T11:00:30Z"), "com.google.android.googlequicksearchbox", emptyMap()),
        )
        assertFalse(watcher.voiceActive)
    }

    @Test
    fun aRefreshThatDropsTheWindowClosesThePause() {
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        val finishedOnTheWeb = FocusPause.parseContext(contextJson(windows = listOf(afternoon)))
        assertEquals(
            FocusPause.Step.Expire(INSTAGRAM),
            watcher.tick(finishedOnTheWeb, inBlock + 500, INSTAGRAM, emptyMap()),
        )
    }

    @Test
    fun afterVoiceTheRecognizerStillInFrontIsNotLeaving() {
        val recognizer = "com.google.android.googlequicksearchbox"
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.voiceStarted()
        watcher.voiceEnded(inBlock + 5_000)
        // The recognizer's resume is the last event read: not "left", the answer is kept.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 5_500, recognizer, emptyMap()))
        // Back in Instagram: the grace ends and leaving is detected again.
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 6_000, INSTAGRAM, emptyMap()))
        assertEquals(
            FocusPause.Step.Dismiss(INSTAGRAM),
            watcher.tick(context, inBlock + 6_500, "com.google.android.apps.nexuslauncher", emptyMap()),
        )
    }

    @Test
    fun theVoiceGraceIsShort() {
        val recognizer = "com.google.android.googlequicksearchbox"
        val watcher = FocusPause.Watcher(OWN)
        watcher.tick(context, inBlock, INSTAGRAM, emptyMap())
        watcher.voiceStarted()
        watcher.voiceEnded(inBlock)
        assertEquals(FocusPause.Step.Nothing, watcher.tick(context, inBlock + 3_000, recognizer, emptyMap()))
        assertEquals(
            FocusPause.Step.Dismiss(INSTAGRAM),
            watcher.tick(context, inBlock + FocusPause.VOICE_GRACE_MS, recognizer, emptyMap()),
        )
    }

    @Test
    fun aVoiceTimeoutEndsAsLeftOnlyWhenTheOwnerIsElsewhere() {
        val away = FocusPause.Watcher(OWN)
        away.tick(context, inBlock, INSTAGRAM, emptyMap())
        away.voiceStarted()
        assertEquals(
            FocusPause.Step.Dismiss(INSTAGRAM),
            away.voiceTimedOut("com.google.android.apps.nexuslauncher", inBlock + 60_000),
        )
        assertNull(away.showingPackage)

        val stayed = FocusPause.Watcher(OWN)
        stayed.tick(context, inBlock, INSTAGRAM, emptyMap())
        stayed.voiceStarted()
        assertEquals(FocusPause.Step.Nothing, stayed.voiceTimedOut(INSTAGRAM, inBlock + 60_000))
        assertEquals(INSTAGRAM, stayed.showingPackage)
        assertFalse(stayed.voiceActive)
    }

    // --- Choices ---------------------------------------------------------------------

    @Test
    fun eachChoiceRecordsAtMostOnceAndGoesWhereItSays() {
        assertEquals(FocusPause.Effect("back", goHome = true, grantOpen = false, openPlanner = false), FocusPause.effectOf(Choice.BACK))
        assertEquals(FocusPause.Effect("skip", goHome = false, grantOpen = true, openPlanner = false), FocusPause.effectOf(Choice.SKIP))
        assertEquals(FocusPause.Effect("back", goHome = false, grantOpen = false, openPlanner = false), FocusPause.effectOf(Choice.LEFT))
        assertEquals(FocusPause.Effect(null, goHome = true, grantOpen = false, openPlanner = false), FocusPause.effectOf(Choice.BACK_TO_IT))
        assertEquals(FocusPause.Effect(null, goHome = false, grantOpen = true, openPlanner = false), FocusPause.effectOf(Choice.OPEN))
        assertEquals(FocusPause.Effect(null, goHome = false, grantOpen = false, openPlanner = true), FocusPause.effectOf(Choice.SPLIT))
    }

    // --- The wire ----------------------------------------------------------------------

    @Test
    fun theRequestMatchesThePauseContract() {
        val back = JSONObject(
            FocusPause.requestJson(FocusPause.Outcome("back", INSTAGRAM, "b1", ms("2026-12-04T10:15:00Z"))),
        )
        assertEquals("back", back.getString("outcome"))
        assertEquals("android", back.getString("platform"))
        assertEquals(INSTAGRAM, back.getString("app_package"))
        assertEquals("b1", back.getString("time_block_id"))
        assertEquals("2026-12-04T10:15:00Z", back.getString("occurred_at"))
        assertFalse(back.has("answer"))
        assertFalse(back.has("domain"))

        val answered = JSONObject(
            FocusPause.requestJson(
                FocusPause.Outcome("answered", INSTAGRAM, "b1", inBlock, answer = "  not sure where to start  "),
            ),
        )
        assertEquals("not sure where to start", answered.getString("answer"))
        assertFalse(answered.has("shortcut"))

        val shortcut = JSONObject(
            FocusPause.requestJson(FocusPause.Outcome("answered", INSTAGRAM, null, inBlock, shortcut = "bored")),
        )
        assertEquals("bored", shortcut.getString("shortcut"))
        assertFalse(shortcut.has("answer"))
        assertFalse(shortcut.has("time_block_id"))
    }

    @Test
    fun aSkipNeverCarriesAnAnswer() {
        val skip = JSONObject(
            FocusPause.requestJson(FocusPause.Outcome("skip", INSTAGRAM, "b1", inBlock, answer = "x")),
        )
        assertFalse(skip.has("answer"))
    }

    @Test
    fun theResponseCarriesTheReplyAndTheSplitAction() {
        val recorded = FocusPause.parseRecorded(
            """
            {"id": "p1", "outcome": "answered", "theme": "not sure how to start", "open_minutes": 5,
             "reply": {"headline": "Write the three headings you already know",
                       "body": "Start with the smallest one.",
                       "action": {"kind": "split_task", "task_id": "t9", "task_title": "Draft the outline"}}}
            """.trimIndent(),
        )
        assertEquals("p1", recorded.id)
        assertEquals("Write the three headings you already know", recorded.reply?.headline)
        assertEquals("Start with the smallest one.", recorded.reply?.body)
        assertEquals(FocusPause.SplitTask("t9", "Draft the outline"), recorded.reply?.split)
        assertEquals("not sure how to start", recorded.theme)
    }

    @Test
    fun noReplyWhenTheModelFailedOrForBackAndSkip() {
        val recorded = FocusPause.parseRecorded(
            """{"id": "p2", "outcome": "skip", "reply": null, "theme": null, "open_minutes": 5}""",
        )
        assertNull(recorded.reply)
        assertNull(recorded.theme)
        assertEquals(5, recorded.openMinutes)
    }

    @Test
    fun theSplitOpensTheWebPlannerOnThePairedServer() {
        assertEquals("https://jarvis-assist.help/planner", FocusPause.plannerUrl("https://jarvis-assist.help/"))
    }

    @Test
    fun copyNamesTheBlockTheAppAndTheMinutes() {
        assertEquals("Back to Deep work", FocusPause.backLabel("Deep work"))
        assertEquals("Open Instagram for 5 min", FocusPause.openLabel("Instagram", 5))
        assertEquals("Split ‘Draft the outline’ into steps", FocusPause.splitLabel("Draft the outline"))
        assertEquals("1 min left", FocusPause.minutesLeftLabel(1))
        assertEquals("45 min left", FocusPause.minutesLeftLabel(45))
    }
}

/** The pause session: what each choice posts and where the owner goes. */
@OptIn(ExperimentalCoroutinesApi::class)
class FocusPauseSessionTest {
    private val context = FocusPause.parseContext(contextJson(running = morning, windows = listOf(morning)))
    private val inBlock = ms("2026-12-04T10:15:00Z")
    private val pause = FocusPause.decide(context, inBlock, INSTAGRAM, emptyMap(), OWN) as Decision.Pause

    private class FakeApi(var reply: FocusPause.Recorded? = null, var fail: Boolean = false) : FocusPauseApi {
        val posted = mutableListOf<FocusPause.Outcome>()

        override fun fetchContext(): String = throw IOException("not used")

        override fun record(outcome: FocusPause.Outcome): FocusPause.Recorded {
            posted.add(outcome)
            if (fail) throw IOException("offline")
            return reply ?: FocusPause.Recorded("p", null, null, 5)
        }
    }

    private class FakeHost : FocusPauseSession.Host {
        val effects = mutableListOf<FocusPause.Effect>()
        var voice = 0

        override fun finish(session: FocusPauseSession, effect: FocusPause.Effect) {
            effects.add(effect)
        }

        override fun startVoice(session: FocusPauseSession) {
            voice++
        }
    }

    private fun session(api: FakeApi, host: FakeHost, voice: Boolean = true): FocusPauseSession {
        val dispatcher = UnconfinedTestDispatcher()
        return FocusPauseSession(
            pause = pause,
            context = context,
            voiceAvailable = voice,
            occurredAtMs = inBlock,
            api = api,
            scope = TestScope(dispatcher),
            host = host,
            io = dispatcher,
        )
    }

    @Test
    fun thePauseShowsTheBlockMinutesChangeAndShortcuts() {
        val state = session(FakeApi(), FakeHost()).state
        assertEquals("Deep work: API redesign", state.blockTitle)
        assertEquals(45, state.minutesLeft)
        assertEquals("Phone stays in the other room after lunch", state.change)
        assertEquals(listOf("not sure how to start", "bored", "a message"), state.shortcuts)
        assertEquals("Instagram", state.appLabel)
        assertEquals(FocusPausePhase.ASK, state.phase)
    }

    @Test
    fun backRecordsBackAndGoesHome() {
        val api = FakeApi()
        val host = FakeHost()
        session(api, host).choose(Choice.BACK)
        assertEquals(listOf("back"), api.posted.map { it.outcome })
        assertEquals("b1", api.posted.single().timeBlockId)
        assertTrue(host.effects.single().goHome)
    }

    @Test
    fun skipRecordsSkipAndOpensTheApp() {
        val api = FakeApi()
        val host = FakeHost()
        val pauseSession = session(api, host)
        pauseSession.choose(Choice.SKIP)
        pauseSession.choose(Choice.BACK)
        assertEquals(listOf("skip"), api.posted.map { it.outcome })
        assertEquals(1, host.effects.size)
        assertTrue(host.effects.single().grantOpen)
    }

    @Test
    fun anAnswerShowsJarvisReplyThenTheAppOpensWithoutASecondRecord() {
        val api = FakeApi(
            reply = FocusPause.Recorded(
                id = "p1",
                reply = FocusPause.Reply(
                    "Write the three headings you already know",
                    "Start with the smallest one.",
                    FocusPause.SplitTask("t9", "Draft the outline"),
                ),
                theme = "not sure how to start",
                openMinutes = 5,
            ),
        )
        val host = FakeHost()
        val pauseSession = session(api, host)
        pauseSession.onAnswerChange("I don't know where to begin")
        pauseSession.submitAnswer()

        val state = pauseSession.state
        assertEquals(FocusPausePhase.REPLIED, state.phase)
        assertEquals("I don't know where to begin", state.asked)
        assertEquals("Write the three headings you already know", state.reply?.headline)
        assertEquals("Draft the outline", pauseSession.split?.taskTitle)
        assertEquals("answered", api.posted.single().outcome)
        assertEquals("I don't know where to begin", api.posted.single().answer)

        // Back and skip are gone once answered; the reply's own buttons move on.
        pauseSession.choose(Choice.BACK)
        assertTrue(host.effects.isEmpty())
        pauseSession.choose(Choice.OPEN)
        assertEquals(1, api.posted.size)
        assertTrue(host.effects.single().grantOpen)
    }

    @Test
    fun aShortcutJoinsItsThemeWithNoTypedAnswer() {
        val api = FakeApi(reply = FocusPause.Recorded("p1", null, "bored", 5))
        val pauseSession = session(api, FakeHost())
        pauseSession.submitShortcut("bored")
        assertEquals("bored", api.posted.single().shortcut)
        assertNull(api.posted.single().answer)
        assertEquals(FocusPausePhase.REPLIED, pauseSession.state.phase)
        assertEquals("bored", pauseSession.state.theme)
    }

    @Test
    fun aFailedAnswerStillEndsInTheReplyStepWithNoReplyLine() {
        val api = FakeApi(fail = true)
        val host = FakeHost()
        val pauseSession = session(api, host)
        pauseSession.onAnswerChange("tired")
        pauseSession.submitAnswer()
        assertEquals(FocusPausePhase.REPLIED, pauseSession.state.phase)
        assertNull(pauseSession.state.reply)
        pauseSession.choose(Choice.OPEN)
        assertTrue(host.effects.single().grantOpen)
    }

    @Test
    fun leavingWhileAskedCountsAsBackButLeavingAfterAnAnswerRecordsNothingMore() {
        val asked = FakeApi()
        session(asked, FakeHost()).choose(Choice.LEFT)
        assertEquals(listOf("back"), asked.posted.map { it.outcome })

        val answered = FakeApi()
        val host = FakeHost()
        val pauseSession = session(answered, host)
        pauseSession.submitShortcut("bored")
        pauseSession.choose(Choice.LEFT)
        assertEquals(listOf("answered"), answered.posted.map { it.outcome })
        assertEquals(null, host.effects.single().record)
    }

    @Test
    fun voiceWordsLandInTheFieldForTheOwnerToSend() {
        val host = FakeHost()
        val pauseSession = session(FakeApi(), host)
        pauseSession.startVoice()
        assertEquals(1, host.voice)
        pauseSession.onAnswerChange("a message")
        pauseSession.onVoiceResult("from my sister")
        assertEquals("a message from my sister", pauseSession.state.answer)
        pauseSession.onVoiceResult(null)
        assertEquals("a message from my sister", pauseSession.state.answer)
    }

    @Test
    fun noVoiceButtonWithoutARecognizer() {
        val host = FakeHost()
        val pauseSession = session(FakeApi(), host, voice = false)
        pauseSession.startVoice()
        assertEquals(0, host.voice)
        assertFalse(pauseSession.state.voiceAvailable)
    }

    @Test
    fun anEmptyAnswerIsNotSent() {
        val api = FakeApi()
        val pauseSession = session(api, FakeHost())
        pauseSession.onAnswerChange("   ")
        pauseSession.submitAnswer()
        assertTrue(api.posted.isEmpty())
        assertEquals(FocusPausePhase.ASK, pauseSession.state.phase)
    }
}

/** The cache in the app's prefs: the context and the open grants. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FocusPauseStoreTest {
    private val prefs = ApplicationProvider.getApplicationContext<Context>()
        .getSharedPreferences("focus_pause_test", Context.MODE_PRIVATE)
    private val store = FocusPause.Store(prefs)
    private val now = ms("2026-12-04T10:15:00Z")

    @Test
    fun theContextIsCachedForOfflineDecisions() {
        assertNull(store.context())
        store.saveContext(contextJson(running = morning), now)
        assertEquals("b1", FocusPause.activeWindow(store.context(), now)?.timeBlockId)
        assertEquals(now, store.fetchedAtMs())
    }

    @Test
    fun aMalformedBodyNeverReplacesAGoodCache() {
        store.saveContext(contextJson(running = morning), now)
        runCatching { store.saveContext("<html>502</html>", now + 1) }
        assertEquals("b1", store.context()?.windows?.single()?.timeBlockId)
        assertEquals(now, store.fetchedAtMs())
    }

    @Test
    fun openGrantsSurviveAndExpire() {
        store.grantOpen(INSTAGRAM, now, 5)
        assertEquals(mapOf(INSTAGRAM to now + 5 * 60_000L), store.openGrants(now + 1_000))
        assertTrue(store.openGrants(now + 5 * 60_000L).isEmpty())
    }

    @Test
    fun clearForgetsEverything() {
        store.saveContext(contextJson(running = morning), now)
        store.grantOpen(INSTAGRAM, now, 5)
        store.clear()
        assertNull(store.context())
        assertTrue(store.openGrants(now).isEmpty())
    }
}
