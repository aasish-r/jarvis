package com.jarvis.wellbeing.finance

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Process
import android.service.notification.StatusBarNotification
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.annotation.Config
import org.robolectric.RobolectricTestRunner

/** The listener's on-device allowlist/filter behaviour (#331), no network. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FinanceNotificationListenerTest {
    private lateinit var context: Context
    private lateinit var store: FinanceCaptureStore
    private lateinit var listener: FinanceNotificationListener

    @Before
    fun setUp() {
        context = ApplicationProvider.getApplicationContext()
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.createNotificationChannel(
            NotificationChannel("test", "Test", NotificationManager.IMPORTANCE_DEFAULT),
        )
        store = FinanceCaptureStore(
            context.getSharedPreferences("listener_test", Context.MODE_PRIVATE).also {
                it.edit().clear().apply()
            },
        )
        listener = Robolectric.buildService(FinanceNotificationListener::class.java)
            .create()
            .get()
    }

    private fun statusBarNotification(packageName: String, title: String, text: String): StatusBarNotification {
        val notification = Notification.Builder(context, "test")
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .build()
        return StatusBarNotification(
            packageName,
            packageName,
            1,
            null,
            1000,
            1000,
            1,
            notification,
            Process.myUserHandle(),
            1_793_404_800_000L,
        )
    }

    @Test
    fun `an allowlisted payment notification is queued`() {
        val queued = listener.capture(
            statusBarNotification(
                "com.google.android.apps.nbu.paisa.user",
                "Payment successful",
                "You paid ₹250.00 to Swiggy",
            ),
            store,
        )
        assertTrue(queued)
        assertEquals(1, store.pendingCount())
        assertEquals("phone", store.pending()[0].source)
    }

    @Test
    fun `a non-allowlisted app is ignored`() {
        val queued = listener.capture(
            statusBarNotification("com.whatsapp", "Rahul", "You paid ₹250.00 to Swiggy"),
            store,
        )
        assertFalse(queued)
        assertEquals(0, store.pendingCount())
    }

    @Test
    fun `an allowlisted app's otp or promo notification is ignored`() {
        assertFalse(
            listener.capture(
                statusBarNotification("com.snapwork.hdfc", "OTP", "OTP is 123456 for ₹500.00"),
                store,
            ),
        )
        assertFalse(
            listener.capture(
                statusBarNotification("net.one97.paytm", "Offer", "Win cashback on recharge!"),
                store,
            ),
        )
        assertEquals(0, store.pendingCount())
    }
}
