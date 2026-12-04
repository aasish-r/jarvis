package com.jarvis.wellbeing

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.printToLog
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.jarvis.wellbeing.ui.FocusPauseCard
import com.jarvis.wellbeing.ui.FocusPauseSession
import com.jarvis.wellbeing.ui.theme.JarvisTheme
import java.io.File
import java.io.IOException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource
import org.junit.rules.TestWatcher
import org.junit.runner.Description
import org.junit.runner.RunWith

private const val PKG = "com.jarvis.wellbeing"

/** A context body as `GET /api/mental/pause/context` sends it, with the Jarvis app as the tracked app. */
private fun contextJson(startMs: Long, endMs: Long, pauses: Boolean = true): String {
    val window = """{"time_block_id": "b1", "title": "Draft the Q1 brief",
        "starts_at": "${FocusPause.formatInstant(startMs)}",
        "ends_at": "${FocusPause.formatInstant(endMs)}", "source": "planned"}"""
    return """
        {"now": "${FocusPause.formatInstant(System.currentTimeMillis())}",
         "running": null, "minutes_left": null, "windows": [$window],
         "change": "Phone stays in the other room after lunch",
         "shortcuts": ["not sure how to start", "bored", "a message"],
         "tracked": [{"id": "t1", "kind": "android", "app_package": "$PKG",
                      "label": "Instagram", "pauses": $pauses}],
         "open_minutes": 5}
    """.trimIndent()
}

private class FakePauseApi : FocusPauseApi {
    val posted = mutableListOf<FocusPause.Outcome>()

    override fun fetchContext(): String = throw IOException("offline in tests")

    override fun record(outcome: FocusPause.Outcome): FocusPause.Recorded {
        synchronized(posted) { posted.add(outcome) }
        if (outcome.outcome != "answered") return FocusPause.Recorded("p0", null, null, 5)
        return FocusPause.Recorded(
            id = "p1",
            reply = FocusPause.Reply(
                headline = "Write the three headings you already know",
                body = "Start with the smallest one; the rest of the brief hangs off it.",
                split = FocusPause.SplitTask("t9", "Draft the Q1 brief"),
            ),
            theme = "not sure how to start",
            openMinutes = 5,
        )
    }

    fun outcomes(): List<String> = synchronized(posted) { posted.map { it.outcome } }
}

/**
 * The pause on a real device (AC7, AC9, AC10). The watch loop runs with the
 * real Usage Access detector and the real overlay window; only the context and
 * the API are fakes. The Jarvis app itself stands in for the tracked app (an
 * empty activity labelled "Instagram"), so no other app on the phone is touched.
 */
@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class FocusPauseOverlayTest {
    /** Outermost, so a failing test is captured before the pause is torn down. */
    @get:Rule(order = 0)
    val cleanup = object : ExternalResource() {
        override fun after() {
            instrumentation.runOnMainSync { controller?.stop() }
            scenario?.close()
            prefs.edit().clear().commit()
        }
    }

    @get:Rule(order = 1)
    val compose = createEmptyComposeRule()

    /**
     * A failing test leaves a screenshot of the moment it failed
     * (`files/qa/557/fail-<test>.png`) and logs the semantics trees it saw.
     */
    @get:Rule(order = 2)
    val failureShot = object : TestWatcher() {
        override fun failed(e: Throwable?, description: Description) {
            runCatching {
                compose.onAllNodes(isRoot(), useUnmergedTree = true)
                    .printToLog("JarvisPauseTest", maxDepth = Int.MAX_VALUE)
            }
            runCatching { capture("fail-${description.methodName}") }
        }
    }

    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context: Context = instrumentation.targetContext
    private val prefs = context.getSharedPreferences("focus_pause_overlay_test", Context.MODE_PRIVATE)
    private val store = FocusPause.Store(prefs)
    private val api = FakePauseApi()
    private var controller: FocusPauseController? = null
    private var scenario: ActivityScenario<ComponentActivity>? = null
    private var idled = false

    @Before
    fun setUp() {
        shell("appops set $PKG SYSTEM_ALERT_WINDOW allow")
        shell("appops set $PKG GET_USAGE_STATS allow")
        prefs.edit().clear().commit()
        shell("input keyevent KEYCODE_HOME")
        SystemClock.sleep(800)
    }

    @Test
    fun openingATrackedAppDuringFocusShowsThePauseWithinASecond() {
        val now = System.currentTimeMillis()
        store.saveContext(contextJson(now - 15 * 60_000L, now + 45 * 60_000L), now)
        startWatching()

        val opened = openTrackedApp()
        compose.waitUntil(timeoutMillis = 3_000) { pauseShown() }
        val elapsed = SystemClock.elapsedRealtime() - opened
        assertTrue("pause took ${elapsed}ms", elapsed <= 1_500)

        compose.onNodeWithTag("focus_pause_block").assertIsDisplayed()
        compose.onNodeWithText("Draft the Q1 brief").assertIsDisplayed()
        compose.onNodeWithText("IN FOCUS · 45 MIN LEFT").assertIsDisplayed()
        compose.onNodeWithText("Phone stays in the other room after lunch").assertIsDisplayed()
        compose.onNodeWithText("What pulled you here?").assertIsDisplayed()
        compose.onNodeWithTag("focus_pause_answer").assertIsDisplayed()
        compose.onNodeWithText("not sure how to start").assertIsDisplayed()
        compose.onNodeWithText("bored").assertIsDisplayed()
        compose.onNodeWithText("a message").assertIsDisplayed()
        compose.onNodeWithText("Back to Draft the Q1 brief").assertIsDisplayed()
        compose.onNodeWithText("Skip and open").assertIsDisplayed()
        capture("pause")

        compose.onNodeWithTag("focus_pause_skip").performClick()
        compose.waitUntil(timeoutMillis = 2_000) { !pauseShown() }
        // Opened through the pause: no second pause while it stays in front.
        SystemClock.sleep(1_500)
        assertFalse(pauseShown())
        waitForPost("skip")
    }

    @Test
    fun anAnswerGetsJarvisReplyAndTheAppOpensForFiveMinutes() {
        val now = System.currentTimeMillis()
        store.saveContext(contextJson(now - 10 * 60_000L, now + 50 * 60_000L), now)
        startWatching()
        openTrackedApp()
        compose.waitUntil(timeoutMillis = 3_000) { pauseShown() }

        compose.onNodeWithTag("focus_pause_answer").performTextInput("No idea where to start the brief")
        capture("pause-typed")
        compose.onNodeWithTag("focus_pause_send").performClick()
        compose.waitUntil(timeoutMillis = 5_000) {
            compose.onAllNodes(hasTestTag("focus_pause_reply")).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithText("Write the three headings you already know").assertIsDisplayed()
        compose.onNodeWithText("Start with the smallest one; the rest of the brief hangs off it.")
            .assertIsDisplayed()
        compose.onNodeWithText("“No idea where to start the brief”").assertIsDisplayed()
        compose.onNodeWithText("Back to it").assertIsDisplayed()
        compose.onNodeWithText("Split ‘Draft the Q1 brief’ into steps").assertIsDisplayed()
        compose.onNodeWithText("Open Instagram for 5 min").assertIsDisplayed()
        capture("reply")

        compose.onNodeWithTag("focus_pause_open").performClick()
        compose.waitUntil(timeoutMillis = 2_000) { !pauseShown() }
        SystemClock.sleep(1_500)
        assertFalse("the app opens for 5 minutes without pausing again", pauseShown())
        assertTrue(store.openGrants(System.currentTimeMillis()).containsKey(PKG))
        assertEquals(listOf("answered"), api.outcomes())
        assertEquals("No idea where to start the brief", api.posted.single().answer)
        assertEquals("b1", api.posted.single().timeBlockId)
    }

    @Test
    fun noPauseAndNoQuestionOutsideAFocusWindow() {
        val now = System.currentTimeMillis()
        // The day's only window ended an hour ago.
        store.saveContext(contextJson(now - 2 * 60 * 60_000L, now - 60 * 60_000L), now)
        startWatching()
        openTrackedApp()
        SystemClock.sleep(2_500)
        assertFalse(pauseShown())
        assertTrue("the watcher stops when no window is running or close", idled)
        assertTrue(api.outcomes().isEmpty())
    }

    @Test
    fun anAppWithThePauseOffNeverPausesEvenDuringFocus() {
        val now = System.currentTimeMillis()
        store.saveContext(contextJson(now - 5 * 60_000L, now + 30 * 60_000L, pauses = false), now)
        startWatching()
        openTrackedApp()
        SystemClock.sleep(2_500)
        assertFalse(pauseShown())
    }

    @Test
    fun backToTheBlockRecordsBackAndLeavesTheApp() {
        val now = System.currentTimeMillis()
        store.saveContext(contextJson(now - 5 * 60_000L, now + 30 * 60_000L), now)
        startWatching()
        openTrackedApp()
        compose.waitUntil(timeoutMillis = 3_000) { pauseShown() }
        compose.onNodeWithTag("focus_pause_back").performClick()
        compose.waitUntil(timeoutMillis = 2_000) { !pauseShown() }
        waitForPost("back")
        assertTrue(store.openGrants(System.currentTimeMillis()).isEmpty())
    }

    private fun startWatching() {
        val running = FocusPauseController(
            appContext = context,
            store = store,
            api = { api },
            // The Jarvis app stands in for the tracked app, so it must not be "own" here.
            ownPackage = "test.not.this.app",
            refreshContext = { false },
            onIdle = { idled = true },
            scope = CoroutineScope(SupervisorJob() + Dispatchers.IO),
        )
        controller = running
        instrumentation.runOnMainSync { running.start() }
        SystemClock.sleep(700)
    }

    /** Bring the stand-in "Instagram" to the front; returns when it is resumed. */
    private fun openTrackedApp(): Long {
        val launched = ActivityScenario.launch(ComponentActivity::class.java)
        scenario = launched
        var resumedAt = 0L
        launched.onActivity { activity ->
            // Compose input is injected straight into views, which is not user
            // activity: keep the screen from timing out while the stand-in is up.
            activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            activity.setContent {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Color(0xFFF0EBE2)),
                    contentAlignment = Alignment.Center,
                ) {
                    Text("Instagram (test stand-in)")
                }
            }
            resumedAt = SystemClock.elapsedRealtime()
        }
        return resumedAt
    }

    /** No Compose root at all (the pause left the app for the home screen) also means not shown. */
    private fun pauseShown(): Boolean =
        try {
            compose.onAllNodes(hasTestTag("focus_pause")).fetchSemanticsNodes().isNotEmpty()
        } catch (e: IllegalStateException) {
            false
        }

    private fun waitForPost(outcome: String) {
        val until = SystemClock.elapsedRealtime() + 3_000
        while (outcome !in api.outcomes() && SystemClock.elapsedRealtime() < until) {
            SystemClock.sleep(100)
        }
        assertEquals(listOf(outcome), api.outcomes())
    }

    /**
     * Save a screenshot under the app's files (`files/qa/557/`) for the done
     * report. `-e holdMs <n>` keeps the state on screen for an `adb screencap`.
     */
    private fun capture(name: String) {
        runCatching { compose.waitForIdle() }
        SystemClock.sleep(300)
        val shot: Bitmap = instrumentation.uiAutomation.takeScreenshot() ?: return
        val dir = File(context.filesDir, "qa/557").apply { mkdirs() }
        File(dir, "$name.png").outputStream().use { shot.compress(Bitmap.CompressFormat.PNG, 100, it) }
        val hold = InstrumentationRegistry.getArguments().getString("holdMs")?.toLongOrNull() ?: 0L
        if (hold > 0) SystemClock.sleep(hold)
    }

    private fun shell(command: String) {
        instrumentation.uiAutomation.executeShellCommand(command).close()
    }
}

/** The card alone, without a window: the pieces AC7 and AC10 name. */
@RunWith(AndroidJUnit4::class)
class FocusPauseCardTest {
    @get:Rule
    val compose = createComposeRule()

    private val now = System.currentTimeMillis()
    private val cached = FocusPause.parseContext(contextJson(now - 60_000L, now + 30 * 60_000L))
    private val pause = FocusPause.decide(cached, now, PKG, emptyMap(), "x") as FocusPause.Decision.Pause

    private class Host : FocusPauseSession.Host {
        val effects = mutableListOf<FocusPause.Effect>()

        override fun finish(session: FocusPauseSession, effect: FocusPause.Effect) {
            effects.add(effect)
        }

        override fun startVoice(session: FocusPauseSession) = Unit
    }

    @Test
    fun aShortcutTapAnswersInOneTap() {
        val api = FakePauseApi()
        val host = Host()
        val session = FocusPauseSession(
            pause = pause,
            context = cached,
            voiceAvailable = true,
            occurredAtMs = now,
            api = api,
            scope = CoroutineScope(SupervisorJob() + Dispatchers.Main),
            host = host,
        )
        compose.setContent {
            JarvisTheme {
                FocusPauseCard(
                    state = session.state,
                    onAnswerChange = session::onAnswerChange,
                    onSubmit = session::submitAnswer,
                    onShortcut = session::submitShortcut,
                    onVoice = session::startVoice,
                    onChoose = session::choose,
                )
            }
        }
        compose.onNodeWithTag("focus_pause_voice").assertIsDisplayed()
        compose.onNodeWithTag("focus_pause_shortcut_0").performClick()
        compose.waitUntil(timeoutMillis = 5_000) {
            compose.onAllNodes(hasTestTag("focus_pause_back_to_it")).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithText("Write the three headings you already know").assertIsDisplayed()
        compose.onNodeWithTag("focus_pause_back_to_it").performClick()
        assertTrue(host.effects.single().goHome)
        assertEquals("not sure how to start", api.posted.single().shortcut)
    }
}
