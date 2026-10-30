package com.jarvis.wellbeing.finance

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** The bounded, content-deduped on-device queue and its upload record (#331). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FinanceCaptureStoreTest {
    private lateinit var store: FinanceCaptureStore

    @Before
    fun setUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val prefs = context.getSharedPreferences("finance_capture_test", Context.MODE_PRIVATE)
        prefs.edit().clear().apply()
        store = FinanceCaptureStore(prefs)
    }

    private fun candidate(
        body: String = "You paid ₹250.00 to Swiggy.",
        postedAtMs: Long = 1_793_404_800_000L,
        source: String = "phone",
    ) = FinanceCaptureCandidate(
        source = source,
        sender = if (source == "phone") "com.google.android.apps.nbu.paisa.user" else "VK-HDFCBK",
        title = "Payment successful",
        body = body,
        postedAtMs = postedAtMs,
    )

    @Test
    fun `enqueue then read back keeps the capture and its identity`() {
        assertTrue(store.enqueue(candidate()))
        val pending = store.pending()
        assertEquals(1, pending.size)
        assertNotNull(pending[0].externalId)
        assertEquals("phone", pending[0].source)
        assertEquals("You paid ₹250.00 to Swiggy.", pending[0].body)
        assertEquals(1, store.pendingCount())
    }

    @Test
    fun `a re-posted notification is not queued twice`() {
        assertTrue(store.enqueue(candidate()))
        // Same text, later post time: the notification updated, not a new payment.
        assertFalse(store.enqueue(candidate(postedAtMs = 1_793_404_900_000L)))
        assertEquals(1, store.pendingCount())
        // A different payment is queued.
        assertTrue(store.enqueue(candidate(body = "₹999 paid to Zepto.")))
        assertEquals(2, store.pendingCount())
    }

    @Test
    fun `the queue is bounded and drops the oldest`() {
        repeat(FinanceCaptureConfig.MAX_QUEUE_ITEMS + 5) { index ->
            store.enqueue(candidate(body = "₹${index + 1}.00 paid to Shop $index."))
        }
        assertEquals(FinanceCaptureConfig.MAX_QUEUE_ITEMS, store.pendingCount())
        assertFalse(
            store.pending().any { it.body.contains("Shop 0.") },
        )
    }

    @Test
    fun `remove deletes only the acknowledged ids`() {
        store.enqueue(candidate(body = "₹1.00 paid to A."))
        store.enqueue(candidate(body = "₹2.00 paid to B."))
        val first = store.pending().first()
        store.remove(setOf(first.externalId))
        assertEquals(1, store.pendingCount())
        assertFalse(store.pending().any { it.externalId == first.externalId })
    }

    @Test
    fun `upload status is recorded quietly`() {
        assertNull(store.lastUploadAtMs())
        store.recordUpload(atMs = 123L, uploaded = 2, error = null)
        assertEquals(123L, store.lastUploadAtMs())
        assertEquals(2, store.lastUploadCount())
        assertNull(store.lastError())

        store.recordUpload(atMs = 456L, uploaded = 0, error = "Upload failed. Jarvis will retry.")
        assertEquals("Upload failed. Jarvis will retry.", store.lastError())
    }

    @Test
    fun `turning sms off clears the opt-in and its queued captures`() {
        store.setSmsOptIn(true)
        assertTrue(store.smsOptIn())
        store.enqueue(candidate(body = "Rs.2.00 debited to B.", source = "sms"))
        store.enqueue(candidate(body = "₹1.00 paid to A."))
        store.setSmsOptIn(false)
        assertFalse(store.smsOptIn())
        assertEquals(1, store.pendingCount())
        assertEquals("phone", store.pending()[0].source)
    }

    @Test
    fun `unpairing clears the queue and the upload record`() {
        store.enqueue(candidate())
        store.recordUpload(atMs = 1L, uploaded = 1, error = null)
        store.clear()
        assertEquals(0, store.pendingCount())
        assertNull(store.lastUploadAtMs())
    }

    @Test
    fun `a corrupt stored queue degrades to empty instead of crashing`() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        context.getSharedPreferences("finance_capture_test", Context.MODE_PRIVATE)
            .edit().putString(FinanceCaptureConfig.PREF_QUEUE, "{not json").apply()
        assertEquals(0, store.pendingCount())
    }
}
