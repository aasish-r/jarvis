package com.jarvis.wellbeing.finance

import android.content.Context
import android.content.Intent
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The debug demo injector feeds the same filter/queue path a real capture uses. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FinanceCaptureDemoReceiverTest {
    private lateinit var context: Context

    @Before
    fun setUp() {
        context = ApplicationProvider.getApplicationContext()
        context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
            .edit().clear().apply()
    }

    private fun demoIntent(packageName: String, text: String): Intent =
        Intent("com.jarvis.wellbeing.DEBUG_CAPTURE").apply {
            putExtra("package", packageName)
            putExtra("title", "Payment successful")
            putExtra("text", text)
            putExtra("posted_at_ms", 1_793_404_800_000L)
        }

    @Test
    fun `an injected allowlisted payment is queued through the normal filter`() {
        FinanceCaptureDemoReceiver().onReceive(
            context,
            demoIntent("com.google.android.apps.nbu.paisa.user", "You paid ₹250.00 to Swiggy"),
        )
        val store = FinanceCaptureStore.forContext(context)
        assertEquals(1, store.pendingCount())
        assertEquals("phone", store.pending()[0].source)
    }

    @Test
    fun `an injected unlisted app or non-transaction text is dropped`() {
        val receiver = FinanceCaptureDemoReceiver()
        receiver.onReceive(context, demoIntent("com.whatsapp", "You paid ₹250.00 to Swiggy"))
        receiver.onReceive(
            context,
            demoIntent("com.snapwork.hdfc", "OTP for your card is 123456"),
        )
        assertEquals(0, FinanceCaptureStore.forContext(context).pendingCount())
    }
}
