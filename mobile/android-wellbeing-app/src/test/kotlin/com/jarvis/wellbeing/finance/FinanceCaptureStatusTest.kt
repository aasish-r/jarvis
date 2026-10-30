package com.jarvis.wellbeing.finance

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Quiet status copy and gating for the More screen's Money capture card (#331). */
class FinanceCaptureStatusTest {
    @Test
    fun `notification access label is on or off`() {
        assertEquals(FinanceCaptureStatus.STATUS_GRANTED, FinanceCaptureStatus.notificationAccessLabel(true))
        assertEquals(FinanceCaptureStatus.STATUS_MISSING, FinanceCaptureStatus.notificationAccessLabel(false))
    }

    @Test
    fun `sms state explains what the owner must do`() {
        assertEquals("Not in this build", FinanceCaptureStatus.smsOptInLabel(false, false, false))
        assertEquals(FinanceCaptureStatus.STATUS_MISSING, FinanceCaptureStatus.smsOptInLabel(true, false, false))
        assertEquals("Allow SMS access", FinanceCaptureStatus.smsOptInLabel(true, true, false))
        assertEquals(FinanceCaptureStatus.STATUS_GRANTED, FinanceCaptureStatus.smsOptInLabel(true, true, true))
    }

    @Test
    fun `last upload is quiet and honest about recency`() {
        val now = 1_800_000_000_000L
        assertEquals("Not uploaded yet", FinanceCaptureStatus.lastUploadLabel(null, 0, null, now))
        assertEquals(
            "Just now · 2 items",
            FinanceCaptureStatus.lastUploadLabel(now - 30_000L, 2, null, now),
        )
        assertEquals(
            "5 min ago · 1 item",
            FinanceCaptureStatus.lastUploadLabel(now - 5 * 60_000L, 1, null, now),
        )
        assertEquals(
            "Upload failed. Jarvis will retry.",
            FinanceCaptureStatus.lastUploadLabel(now, 0, "Upload failed. Jarvis will retry.", now),
        )
    }

    @Test
    fun `upload is enabled only for a paired device with queued captures`() {
        assertFalse(FinanceCaptureStatus.canUpload(paired = false, pending = 3))
        assertFalse(FinanceCaptureStatus.canUpload(paired = true, pending = 0))
        assertTrue(FinanceCaptureStatus.canUpload(paired = true, pending = 1))
    }

    @Test
    fun `the allowlist copy names the apps and stays finite`() {
        val summary = FinanceCaptureStatus.allowlistSummary()
        assertTrue(summary.contains("Google Pay"))
        assertTrue(summary.contains("HDFC Bank"))
        assertTrue(summary.length < 400)
    }
}
