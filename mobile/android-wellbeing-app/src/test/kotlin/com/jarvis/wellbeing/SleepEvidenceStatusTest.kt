package com.jarvis.wellbeing

import com.jarvis.wellbeing.SleepEvidence.SleepConfidence
import com.jarvis.wellbeing.SleepEvidence.SleepSource
import com.jarvis.wellbeing.SleepEvidence.SleepWindow
import com.jarvis.wellbeing.SleepEvidence.SleepWindowEvidence
import com.jarvis.wellbeing.SleepEvidenceStatus.Mode
import java.time.LocalDate
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pins the "no silent collection" rules: consent gates capture, the card tells
 * the truth about which sources actually work, and withdrawing consent deletes
 * the retained evidence.
 */
class SleepEvidenceStatusTest {
    private val zone: ZoneId = ZoneId.of("Asia/Kolkata")
    private val oct18: LocalDate = LocalDate.of(2026, 10, 18)
    private val oct19: LocalDate = LocalDate.of(2026, 10, 19)
    private val oct20: LocalDate = LocalDate.of(2026, 10, 20)

    private fun ms(date: LocalDate, hour: Int, minute: Int = 0): Long =
        date.atTime(hour, minute).atZone(zone).toInstant().toEpochMilli()

    @Test
    fun modeReflectsPairingConsentAndPermissions() {
        assertEquals(
            Mode.UNPAIRED,
            SleepEvidenceStatus.mode(false, true, true, true, true),
        )
        assertEquals(
            Mode.OFF,
            SleepEvidenceStatus.mode(true, false, true, true, true),
        )
        assertEquals(
            Mode.HEALTH_CONNECT_AND_ACTIVITY,
            SleepEvidenceStatus.mode(true, true, true, true, true),
        )
        assertEquals(
            Mode.PHONE_ACTIVITY_ONLY,
            SleepEvidenceStatus.mode(true, true, true, true, false),
        )
        assertEquals(
            Mode.HEALTH_CONNECT_ONLY,
            SleepEvidenceStatus.mode(true, true, false, true, true),
        )
        assertEquals(
            Mode.PERMISSION_NEEDED,
            SleepEvidenceStatus.mode(true, true, false, true, false),
        )
        assertEquals(
            Mode.PHONE_ACTIVITY_ONLY,
            SleepEvidenceStatus.mode(true, true, true, false, false),
        )
    }

    @Test
    fun summariesStateTheTruthAboutEachMode() {
        assertEquals("Off", SleepEvidenceStatus.summary(Mode.OFF))
        assertEquals("Pair Jarvis first", SleepEvidenceStatus.summary(Mode.UNPAIRED))
        assertEquals("Permission needed", SleepEvidenceStatus.summary(Mode.PERMISSION_NEEDED))
        assertEquals(
            "Phone activity + Health Connect sleep",
            SleepEvidenceStatus.summary(Mode.HEALTH_CONNECT_AND_ACTIVITY),
        )
        assertEquals(
            "Phone activity only",
            SleepEvidenceStatus.summary(Mode.PHONE_ACTIVITY_ONLY),
        )
        assertEquals(
            "Health Connect sleep only",
            SleepEvidenceStatus.summary(Mode.HEALTH_CONNECT_ONLY),
        )
    }

    @Test
    fun captureRequiresPairingAndExplicitConsent() {
        assertTrue(SleepEvidenceStatus.canCapture(paired = true, consent = true))
        assertFalse(SleepEvidenceStatus.canCapture(paired = true, consent = false))
        assertFalse(SleepEvidenceStatus.canCapture(paired = false, consent = true))
        assertFalse(SleepEvidenceStatus.canCapture(paired = false, consent = false))
    }

    @Test
    fun permissionActionsOnlyShowWhileConsentIsOn() {
        assertTrue(SleepEvidenceStatus.canRequestSleepPermission(true, true, false))
        assertFalse(SleepEvidenceStatus.canRequestSleepPermission(false, true, false))
        assertFalse(SleepEvidenceStatus.canRequestSleepPermission(true, true, true))
        assertTrue(SleepEvidenceStatus.canRequestUsageAccess(true, false))
        assertFalse(SleepEvidenceStatus.canRequestUsageAccess(false, false))
        assertFalse(SleepEvidenceStatus.canRequestUsageAccess(true, true))
    }

    @Test
    fun turningConsentOffDeletesEvidence() {
        assertTrue(SleepEvidenceStatus.deletesOnToggle(enabledBefore = true, enabledAfter = false))
        assertFalse(SleepEvidenceStatus.deletesOnToggle(true, true))
        assertFalse(SleepEvidenceStatus.deletesOnToggle(false, true))
        assertFalse(SleepEvidenceStatus.deletesOnToggle(false, false))
    }

    @Test
    fun lastNightPicksTheMostRecentWindowAndLabelsIt() {
        val older = SleepWindow(
            ms(oct18, 23),
            ms(oct19, 6),
            SleepSource.PHONE_ACTIVITY,
            SleepConfidence.LOW,
            SleepWindowEvidence(0, 420),
        )
        val recent = SleepWindow(
            ms(oct19, 22, 31),
            ms(oct20, 6, 45),
            SleepSource.HEALTH_CONNECT,
            SleepConfidence.HIGH,
            SleepWindowEvidence(1, 0),
        )
        val snapshot = SleepEvidence.EvidenceSnapshot(sleepWindows = listOf(older, recent))
        assertEquals(recent, SleepEvidenceStatus.lastNight(snapshot))
        assertEquals(
            "22:31 → 06:45 · high · Health Connect",
            SleepEvidenceStatus.lastNightLabel(recent, zone),
        )
        assertEquals(
            "23:00 → 06:00 · low · Phone activity",
            SleepEvidenceStatus.lastNightLabel(older, zone),
        )
        assertNull(SleepEvidenceStatus.lastNight(SleepEvidence.EvidenceSnapshot()))
        assertEquals("No nights yet", SleepEvidenceStatus.lastNightLabel(null, zone))
    }

    @Test
    fun retainedNightsLabelReadsNaturally() {
        assertEquals("No nights yet", SleepEvidenceStatus.nightsLabel(0))
        assertEquals("1 night retained", SleepEvidenceStatus.nightsLabel(1))
        assertEquals("7 nights retained", SleepEvidenceStatus.nightsLabel(7))
    }

    @Test
    fun consentCopyNamesSourcesAndDerivedOnlyUpload() {
        val copy = SleepEvidenceStatus.consentCopy()
        assertTrue(copy.contains("Health Connect"))
        assertTrue(copy.contains("screen activity"))
        assertTrue(copy.contains("derived") || copy.contains("inferred"))
        assertTrue(copy.contains("never a raw activity stream"))
    }
}
