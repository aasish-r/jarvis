package com.jarvis.wellbeing.ui.more

import android.Manifest
import android.app.Application
import android.content.Context
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import com.jarvis.wellbeing.PairingApi
import com.jarvis.wellbeing.finance.FinanceCaptureStore
import com.jarvis.wellbeing.finance.FinanceSmsBackfill
import com.jarvis.wellbeing.finance.FinanceSmsBackfillRunner
import com.jarvis.wellbeing.finance.FinanceSmsBackfillStatus
import com.jarvis.wellbeing.finance.SmsBackfillProgress
import com.jarvis.wellbeing.finance.SmsBackfillSummary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * The Past bank messages UI state machine (#339): disabled guidance, the running
 * state, the summary result and the quiet failure state. The inbox/upload runner
 * is a fake, so no network and no SMS database.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FinanceSmsBackfillUiStateTest {
    private lateinit var application: Application
    private lateinit var prefs: SharedPreferences
    private lateinit var store: FinanceCaptureStore
    private lateinit var runner: FakeRunner

    private class FakeRunner(
        private val result: SmsBackfillSummary = SmsBackfillSummary(),
        private val failure: Exception? = null,
        private val progress: List<SmsBackfillProgress> = emptyList(),
    ) : FinanceSmsBackfillRunner {
        var calls = 0
            private set

        override fun run(
            context: Context,
            onProgress: (SmsBackfillProgress) -> Unit,
        ): SmsBackfillSummary {
            calls += 1
            progress.forEach(onProgress)
            failure?.let { throw it }
            return result
        }
    }

    @Before
    fun setUp() {
        application = ApplicationProvider.getApplicationContext()
        prefs = PairingApi.prefs(application)
        prefs.edit().clear().apply()
        application.getSharedPreferences("finance_capture_test", Context.MODE_PRIVATE)
            .edit().clear().apply()
        store = FinanceCaptureStore.forContext(application)
        runner = FakeRunner()
    }

    private fun pairedState(runner: FinanceSmsBackfillRunner): MoreState {
        val dispatcher = UnconfinedTestDispatcher()
        val state = MoreState(application, CoroutineScope(dispatcher), runner, dispatcher)
        // Pair after construction so init's coaching refresh never makes a call.
        prefs.edit()
            .putString("device_token", "device-id.secret")
            .putString("server_url", "https://jarvis.test")
            .apply()
        state.syncFromPrefs()
        return state
    }

    private fun grantSmsPermission() {
        shadowOf(application).grantPermissions(Manifest.permission.READ_SMS)
    }

    @Test
    fun `import is disabled with a one-line reason until paired opted in and permitted`() {
        val dispatcher = UnconfinedTestDispatcher()
        val state = MoreState(application, CoroutineScope(dispatcher), runner, dispatcher)

        assertFalse(state.canImportPastSms)
        assertEquals(FinanceSmsBackfillStatus.DISABLED_NOT_PAIRED, state.financeBackfillHint)

        prefs.edit()
            .putString("device_token", "device-id.secret")
            .putString("server_url", "https://jarvis.test")
            .apply()
        state.syncFromPrefs()
        assertFalse(state.canImportPastSms)
        assertEquals(FinanceSmsBackfillStatus.DISABLED_SMS_OFF, state.financeBackfillHint)

        store.setSmsOptIn(true)
        state.syncFromPrefs()
        assertFalse(state.canImportPastSms)
        assertEquals(FinanceSmsBackfillStatus.DISABLED_NO_PERMISSION, state.financeBackfillHint)

        grantSmsPermission()
        state.syncFromPrefs()
        assertTrue(state.canImportPastSms)
        assertNull(state.financeBackfillHint)
    }

    @Test
    fun `a confirmed import runs, reports progress and lands on a summary`() {
        grantSmsPermission()
        store.setSmsOptIn(true)
        runner = FakeRunner(
            result = SmsBackfillSummary(scanned = 40, matched = 2, imported = 2, uploaded = 2),
            progress = listOf(SmsBackfillProgress(scanned = 20, matched = 1, imported = 1, uploaded = 1)),
        )
        val state = pairedState(runner)

        state.importPastSms()

        assertEquals(1, runner.calls)
        assertFalse(state.financeBackfillRunning)
        assertTrue(state.financeBackfillSummary.startsWith("Imported 2 bank messages"))
        assertTrue(state.financeBackfillProgress.contains("Scanned"))
        // The header's last-import line refreshes after a successful run.
        assertEquals(
            "Last import: just now",
            state.financeBackfillLast,
        )
    }

    @Test
    fun `the continue affordance follows the persisted cutoff`() {
        grantSmsPermission()
        store.setSmsOptIn(true)
        val state = pairedState(runner)

        assertFalse(state.financeBackfillCanContinue)

        store.setBackfillCutoffMs(System.currentTimeMillis() - 5 * 86_400_000L)
        state.syncFromPrefs()
        assertTrue(state.financeBackfillCanContinue)

        // A finished window clears the affordance.
        store.setBackfillCutoffMs(
            System.currentTimeMillis() - FinanceSmsBackfill.WINDOW_MS - 1,
        )
        state.syncFromPrefs()
        assertFalse(state.financeBackfillCanContinue)
    }

    @Test
    fun `a failed import is a quiet summary, not a crash`() {
        grantSmsPermission()
        store.setSmsOptIn(true)
        runner = FakeRunner(failure = IllegalStateException("boom"))
        val state = pairedState(runner)

        state.importPastSms()

        assertFalse(state.financeBackfillRunning)
        assertEquals(
            "Import failed. Retry to continue where it stopped.",
            state.financeBackfillSummary,
        )
    }

    @Test
    fun `tapping import while disabled explains why and never runs`() {
        val state = pairedState(runner)

        state.importPastSms()

        assertEquals(0, runner.calls)
        assertEquals(FinanceSmsBackfillStatus.DISABLED_SMS_OFF, state.financeMessage)
    }

    @Test
    fun `an import with no matches says nothing was found`() {
        grantSmsPermission()
        store.setSmsOptIn(true)
        runner = FakeRunner(result = SmsBackfillSummary(scanned = 30, matched = 0))
        val state = pairedState(runner)

        state.importPastSms()

        assertEquals(
            "No bank messages in that older stretch — run again to continue.",
            state.financeBackfillSummary,
        )
        assertNull(state.financeBackfillLast)
    }

    @Test
    fun `the not-in-this-build state never offers the action`() {
        // A Play build compiles SMS capture out; the UI says so instead of
        // pretending the import exists.
        assertEquals(
            FinanceSmsBackfillStatus.DISABLED_NOT_IN_BUILD,
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = false,
                paired = true,
                optedIn = true,
                permissionGranted = true,
            ),
        )
        assertFalse(
            FinanceSmsBackfillStatus.canImport(
                buildEnabled = false,
                paired = true,
                optedIn = true,
                permissionGranted = true,
                running = false,
            ),
        )
    }
}
