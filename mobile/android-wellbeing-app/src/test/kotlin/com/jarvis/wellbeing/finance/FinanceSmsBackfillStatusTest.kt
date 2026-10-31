package com.jarvis.wellbeing.finance

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Quiet copy and gating for the Past bank messages section (#339). */
class FinanceSmsBackfillStatusTest {
    @Test
    fun `disabled hints explain the one blocking precondition`() {
        assertEquals(
            FinanceSmsBackfillStatus.DISABLED_NOT_IN_BUILD,
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = false, paired = true, optedIn = true, permissionGranted = true,
            ),
        )
        assertEquals(
            FinanceSmsBackfillStatus.DISABLED_NOT_PAIRED,
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = true, paired = false, optedIn = true, permissionGranted = true,
            ),
        )
        assertEquals(
            FinanceSmsBackfillStatus.DISABLED_SMS_OFF,
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = true, paired = true, optedIn = false, permissionGranted = true,
            ),
        )
        assertEquals(
            FinanceSmsBackfillStatus.DISABLED_NO_PERMISSION,
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = true, paired = true, optedIn = true, permissionGranted = false,
            ),
        )
        assertNull(
            FinanceSmsBackfillStatus.disabledHint(
                buildEnabled = true, paired = true, optedIn = true, permissionGranted = true,
            ),
        )
    }

    @Test
    fun `import is enabled only when every gate passes and nothing is running`() {
        assertTrue(FinanceSmsBackfillStatus.canImport(true, true, true, true, running = false))
        assertFalse(FinanceSmsBackfillStatus.canImport(true, true, true, true, running = true))
        assertFalse(FinanceSmsBackfillStatus.canImport(true, true, false, true, running = false))
        assertFalse(FinanceSmsBackfillStatus.canImport(false, true, true, true, running = false))
    }

    @Test
    fun `progress is quiet and monotonic in what it says`() {
        assertEquals(
            "Reading messages…",
            FinanceSmsBackfillStatus.progressLabel(SmsBackfillProgress(0, 0, 0, 0)),
        )
        assertEquals(
            "Scanned 20 message(s)…",
            FinanceSmsBackfillStatus.progressLabel(SmsBackfillProgress(20, 0, 0, 0)),
        )
        assertEquals(
            "Scanned 60 · 4 bank message(s) found",
            FinanceSmsBackfillStatus.progressLabel(SmsBackfillProgress(60, 4, 4, 0)),
        )
    }

    @Test
    fun `summary distinguishes empty nothing-found imported and idempotent re-runs`() {
        assertEquals(
            "No messages in the last year to scan.",
            FinanceSmsBackfillStatus.summaryLabel(SmsBackfillSummary(scanned = 0)),
        )
        assertEquals(
            "No bank messages in that older stretch — run again to continue.",
            FinanceSmsBackfillStatus.summaryLabel(SmsBackfillSummary(scanned = 40, matched = 0)),
        )
        assertEquals(
            "Imported 3 bank messages for review · run again to continue older",
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(scanned = 40, matched = 3, imported = 3, uploaded = 3),
            ),
        )
        assertEquals(
            "Imported 1 bank message for review · 2 already imported · " +
                "run again to continue older",
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(
                    scanned = 40,
                    matched = 3,
                    imported = 1,
                    uploaded = 1,
                    duplicates = 2,
                ),
            ),
        )
        assertEquals(
            "Already imported — run again to continue older.",
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(scanned = 40, matched = 3, imported = 0, alreadyQueued = 3),
            ),
        )
        assertEquals(
            "Imported 2 bank messages for review · that's all your bank SMS from the last year",
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(
                    scanned = 40,
                    matched = 2,
                    imported = 2,
                    uploaded = 2,
                    historyComplete = true,
                ),
            ),
        )
        assertEquals(
            "Nothing older to import — you're through the last year.",
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(scanned = 0, historyComplete = true),
            ),
        )
        assertEquals(
            FinanceCaptureUploader.ERROR_NOT_PAIRED,
            FinanceSmsBackfillStatus.summaryLabel(
                SmsBackfillSummary(error = FinanceCaptureUploader.ERROR_NOT_PAIRED),
            ),
        )
    }

    @Test
    fun `last import label is relative and absent before the first run`() {
        val now = 1_800_000_000_000L
        assertNull(FinanceSmsBackfillStatus.lastImportLabel(null, now))
        assertEquals(
            "Last import: 5 min ago",
            FinanceSmsBackfillStatus.lastImportLabel(now - 5 * 60_000L, now),
        )
        assertEquals(
            "Last import: 2 d ago",
            FinanceSmsBackfillStatus.lastImportLabel(now - 2 * 1_440L * 60_000L, now),
        )
    }

    @Test
    fun `copy says notifications cannot be recovered`() {
        assertTrue(
            FinanceSmsBackfillStatus.NOT_RECOVERABLE.lowercase().contains("can't be recovered"),
        )
        assertTrue(FinanceSmsBackfillStatus.CONFIRMATION.lowercase().contains("one-time"))
        assertTrue(FinanceSmsBackfillStatus.EXPLAINER.lowercase().contains("allowlisted"))
    }
}
