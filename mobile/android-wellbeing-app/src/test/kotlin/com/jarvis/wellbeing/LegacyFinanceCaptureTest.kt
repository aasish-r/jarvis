package com.jarvis.wellbeing

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The one-time wipe of phone/SMS capture data left on upgraded devices (#351). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class LegacyFinanceCaptureTest {
    private val prefs =
        ApplicationProvider.getApplicationContext<Context>()
            .getSharedPreferences("legacy_finance_capture_test", Context.MODE_PRIVATE)

    @Test
    fun purgeRemovesCaptureKeysAndKeepsEverythingElse() {
        prefs.edit().apply {
            LegacyFinanceCapture.KEYS.forEach { putString(it, "raw bank alert") }
            putString(WellbeingSync.PREF_DEVICE_TOKEN, "token")
        }.commit()

        LegacyFinanceCapture.purge(prefs)

        LegacyFinanceCapture.KEYS.forEach { assertFalse(it, prefs.contains(it)) }
        assertEquals("token", prefs.getString(WellbeingSync.PREF_DEVICE_TOKEN, null))
    }

    @Test
    fun purgeIsIdempotent() {
        prefs.edit().putString("finance_capture_queue", "[]").commit()

        LegacyFinanceCapture.purge(prefs)
        LegacyFinanceCapture.purge(prefs)

        assertTrue(prefs.all.isEmpty())
    }
}
