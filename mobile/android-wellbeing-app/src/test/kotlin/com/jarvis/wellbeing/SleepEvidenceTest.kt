package com.jarvis.wellbeing

import android.app.usage.UsageEvents
import androidx.health.connect.client.records.SleepSessionRecord
import com.jarvis.wellbeing.SleepEvidence.ActivityKind
import com.jarvis.wellbeing.SleepEvidence.DeviceActivityState
import com.jarvis.wellbeing.SleepEvidence.DeviceTransition
import com.jarvis.wellbeing.SleepEvidence.SleepConfidence
import com.jarvis.wellbeing.SleepEvidence.SleepSession
import com.jarvis.wellbeing.SleepEvidence.SleepSource
import com.jarvis.wellbeing.SleepEvidence.SleepWindowEvidence
import java.time.LocalDate
import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SleepEvidenceTest {
    private val zone: ZoneId = ZoneId.of("Asia/Kolkata")
    private val oct18: LocalDate = LocalDate.of(2026, 10, 18)
    private val oct19: LocalDate = LocalDate.of(2026, 10, 19)
    private val oct20: LocalDate = LocalDate.of(2026, 10, 20)
    private val oct21: LocalDate = LocalDate.of(2026, 10, 21)

    private fun ms(date: LocalDate, hour: Int, minute: Int = 0): Long =
        date.atTime(hour, minute).atZone(zone).toInstant().toEpochMilli()

    private fun nowMs(): Long = ms(oct20, 18) // after the Oct 20 night completed

    private fun nightStart(): Long = ms(oct19, 20)

    private fun nightEnd(): Long = ms(oct20, 12)

    // --- transition mapping -------------------------------------------------

    @Test
    fun screenTransitionsMapToDeviceActivityStates() {
        assertEquals(
            DeviceActivityState.ACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.SCREEN_INTERACTIVE),
        )
        assertEquals(
            DeviceActivityState.ACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.KEYGUARD_HIDDEN),
        )
        assertEquals(
            DeviceActivityState.ACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.DEVICE_STARTUP),
        )
        assertEquals(
            DeviceActivityState.INACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.SCREEN_NON_INTERACTIVE),
        )
        assertEquals(
            DeviceActivityState.INACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.KEYGUARD_SHOWN),
        )
        assertEquals(
            DeviceActivityState.INACTIVE,
            SleepEvidence.screenState(UsageEvents.Event.DEVICE_SHUTDOWN),
        )
        assertNull(SleepEvidence.screenState(UsageEvents.Event.MOVE_TO_FOREGROUND))
        assertEquals(
            DeviceActivityState.ACTIVE,
            SleepEvidence.appState(UsageEvents.Event.MOVE_TO_FOREGROUND),
        )
        assertEquals(
            DeviceActivityState.INACTIVE,
            SleepEvidence.appState(UsageEvents.Event.MOVE_TO_BACKGROUND),
        )
        assertNull(SleepEvidence.appState(UsageEvents.Event.SCREEN_INTERACTIVE))
    }

    @Test
    fun stageKeysAreCanonical() {
        assertEquals("awake", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_AWAKE))
        assertEquals("sleeping", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_SLEEPING))
        assertEquals("light", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_LIGHT))
        assertEquals("deep", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_DEEP))
        assertEquals("rem", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_REM))
        assertEquals("out_of_bed", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_OUT_OF_BED))
        assertEquals("unknown", SleepEvidence.stageKey(SleepSessionRecord.STAGE_TYPE_UNKNOWN))
    }

    // --- activity timeline --------------------------------------------------

    @Test
    fun activityTimelineBuildsMergedWindows() {
        val timeline = SleepEvidence.activityTimeline(
            transitions = listOf(
                DeviceTransition(ms(oct19, 22), DeviceActivityState.ACTIVE),
                DeviceTransition(ms(oct19, 23), DeviceActivityState.INACTIVE),
                DeviceTransition(ms(oct20, 7), DeviceActivityState.ACTIVE),
            ),
            windowStartMs = nightStart(),
            windowEndMs = nightEnd(),
        )
        assertEquals(
            listOf(
                SleepEvidence.ActivityWindow(ms(oct19, 22), ms(oct19, 23), ActivityKind.ACTIVE),
                SleepEvidence.ActivityWindow(ms(oct19, 23), ms(oct20, 7), ActivityKind.INACTIVE),
                SleepEvidence.ActivityWindow(ms(oct20, 7), nightEnd(), ActivityKind.ACTIVE),
            ),
            timeline.windows,
        )
        assertEquals(DeviceActivityState.ACTIVE, timeline.lastState)
        assertEquals(ms(oct20, 7), timeline.lastStateSinceMs)
    }

    @Test
    fun activityTimelineCarriesTrailingStateAcrossBatches() {
        val timeline = SleepEvidence.activityTimeline(
            transitions = listOf(
                DeviceTransition(ms(oct19, 22), DeviceActivityState.ACTIVE),
            ),
            windowStartMs = nightStart(),
            windowEndMs = nightEnd(),
            initialState = DeviceActivityState.INACTIVE,
            stateSinceMs = ms(oct19, 19),
        )
        assertEquals(
            listOf(
                SleepEvidence.ActivityWindow(nightStart(), ms(oct19, 22), ActivityKind.INACTIVE),
                SleepEvidence.ActivityWindow(ms(oct19, 22), nightEnd(), ActivityKind.ACTIVE),
            ),
            timeline.windows,
        )
        assertEquals(DeviceActivityState.ACTIVE, timeline.lastState)
        assertEquals(ms(oct19, 22), timeline.lastStateSinceMs)
    }

    @Test
    fun activityTimelineDropsNoiseShorterThanFiveMinutes() {
        val start = ms(oct20, 10)
        val end = ms(oct20, 11)
        val timeline = SleepEvidence.activityTimeline(
            transitions = listOf(
                DeviceTransition(start + 5 * MINUTE, DeviceActivityState.ACTIVE),
                DeviceTransition(start + 8 * MINUTE, DeviceActivityState.INACTIVE),
                DeviceTransition(start + 20 * MINUTE, DeviceActivityState.ACTIVE),
            ),
            windowStartMs = start,
            windowEndMs = end,
        )
        assertEquals(
            listOf(
                SleepEvidence.ActivityWindow(
                    start + 8 * MINUTE,
                    start + 20 * MINUTE,
                    ActivityKind.INACTIVE,
                ),
                SleepEvidence.ActivityWindow(start + 20 * MINUTE, end, ActivityKind.ACTIVE),
            ),
            timeline.windows,
        )
    }

    @Test
    fun activityTimelineIgnoresTransitionsOutsideTheWindow() {
        val timeline = SleepEvidence.activityTimeline(
            transitions = listOf(
                DeviceTransition(ms(oct19, 10), DeviceActivityState.ACTIVE),
                DeviceTransition(ms(oct21, 10), DeviceActivityState.INACTIVE),
            ),
            windowStartMs = nightStart(),
            windowEndMs = nightEnd(),
        )
        assertTrue(timeline.windows.isEmpty())
        assertNull(timeline.lastState)
    }

    // --- nights -------------------------------------------------------------

    @Test
    fun completedNightsExcludeTheOngoingNight() {
        val nights = SleepEvidence.completedNights(nowMs(), zone, count = 14)
        assertEquals(14, nights.size)
        assertEquals(oct20, nights.last().date)
        assertEquals(oct19, nights[13 - 1].date)
        assertEquals(ms(oct19, 20), nights.last().startMs)
        assertEquals(ms(oct20, 12), nights.last().endMs)

        val morning = SleepEvidence.completedNights(ms(oct20, 9), zone, count = 14)
        assertEquals(oct19, morning.last().date)
        assertEquals(ms(oct19, 12), morning.last().endMs)
    }

    @Test
    fun completedNightsHandleDaylightSavingZones() {
        val berlin = ZoneId.of("Europe/Berlin")
        val now = LocalDate.of(2026, 11, 2).atTime(13, 0).atZone(berlin).toInstant().toEpochMilli()
        val nights = SleepEvidence.completedNights(now, berlin, count = 5)
        assertEquals(5, nights.size)
        for (night in nights) {
            assertTrue(night.startMs < night.endMs)
        }
        assertTrue(nights[0].date < nights.last().date)
    }

    // --- sleep windows ------------------------------------------------------

    @Test
    fun healthConnectSessionBecomesHighConfidenceWindow() {
        val session = SleepSession(
            sourceId = "hc-1",
            startMs = ms(oct19, 22, 30),
            endMs = ms(oct20, 6, 45),
            sourceLabel = "com.google.android.apps.healthdata",
            stageMinutes = mapOf("deep" to 95, "light" to 210, "rem" to 80, "awake" to 18),
        )
        val windows = SleepEvidence.deriveSleepWindows(nowMs(), zone, sessions = listOf(session))
        assertEquals(1, windows.size)
        val window = windows.single()
        assertEquals(SleepSource.HEALTH_CONNECT, window.source)
        assertEquals(SleepConfidence.HIGH, window.confidence)
        assertEquals(session.startMs, window.startMs)
        assertEquals(session.endMs, window.endMs)
        assertEquals(1, window.evidence.sleepSessions)
        assertEquals(95, window.evidence.stageMinutes["deep"])
    }

    @Test
    fun healthConnectWithoutStagesIsMedium() {
        val session = SleepSession(
            sourceId = "hc-2",
            startMs = ms(oct19, 23),
            endMs = ms(oct20, 3),
            sourceLabel = "watch",
        )
        val window = SleepEvidence.deriveSleepWindows(nowMs(), zone, sessions = listOf(session)).single()
        assertEquals(SleepSource.HEALTH_CONNECT, window.source)
        assertEquals(SleepConfidence.MEDIUM, window.confidence)
    }

    @Test
    fun shortHealthcareSessionIsLowConfidence() {
        val session = SleepSession(
            sourceId = "hc-3",
            startMs = ms(oct19, 23),
            endMs = ms(oct20, 0, 30),
            sourceLabel = "watch",
        )
        val window = SleepEvidence.deriveSleepWindows(nowMs(), zone, sessions = listOf(session)).single()
        assertEquals(SleepConfidence.LOW, window.confidence)
    }

    @Test
    fun sessionsWithinAnHourGapMergeIntoOneWindow() {
        val sessions = listOf(
            SleepSession("a", ms(oct19, 22), ms(oct20, 1), "watch"),
            SleepSession("b", ms(oct20, 1, 20), ms(oct20, 6), "watch"),
        )
        val window = SleepEvidence.deriveSleepWindows(nowMs(), zone, sessions = sessions).single()
        assertEquals(ms(oct19, 22), window.startMs)
        assertEquals(ms(oct20, 6), window.endMs)
        assertEquals(2, window.evidence.sleepSessions)
    }

    @Test
    fun daytimeNapIsNotANightlyWindow() {
        val nap = SleepSession(
            sourceId = "nap",
            startMs = ms(oct20, 14),
            endMs = ms(oct20, 15),
            sourceLabel = "watch",
        )
        assertTrue(SleepEvidence.deriveSleepWindows(nowMs(), zone, sessions = listOf(nap)).isEmpty())
    }

    @Test
    fun phoneActivityFallbackIsMediumForALongQuietNight() {
        val inactive = SleepEvidence.ActivityWindow(
            ms(oct19, 23),
            ms(oct20, 6, 30),
            ActivityKind.INACTIVE,
        )
        val window = SleepEvidence.deriveSleepWindows(
            nowMs(), zone, activityWindows = listOf(inactive),
        ).single()
        assertEquals(SleepSource.PHONE_ACTIVITY, window.source)
        assertEquals(SleepConfidence.MEDIUM, window.confidence)
        assertEquals(ms(oct19, 23), window.startMs)
        assertEquals(ms(oct20, 6, 30), window.endMs)
        assertEquals(450, window.evidence.activityGapMinutes)
    }

    @Test
    fun phoneActivityFallbackIsLowForAShortQuietNight() {
        val inactive = SleepEvidence.ActivityWindow(
            ms(oct19, 23),
            ms(oct20, 3, 30),
            ActivityKind.INACTIVE,
        )
        val window = SleepEvidence.deriveSleepWindows(
            nowMs(), zone, activityWindows = listOf(inactive),
        ).single()
        assertEquals(SleepConfidence.LOW, window.confidence)
    }

    @Test
    fun phoneActivityIsLowWhenInterrupted() {
        val inactive = SleepEvidence.ActivityWindow(
            ms(oct19, 23),
            ms(oct20, 7),
            ActivityKind.INACTIVE,
        )
        val active = SleepEvidence.ActivityWindow(
            ms(oct20, 2),
            ms(oct20, 2, 30),
            ActivityKind.ACTIVE,
        )
        val window = SleepEvidence.deriveSleepWindows(
            nowMs(), zone, activityWindows = listOf(inactive, active),
        ).single()
        assertEquals(SleepConfidence.LOW, window.confidence)
    }

    @Test
    fun phoneActivityShorterThanFourHoursIsNotSleep() {
        val inactive = SleepEvidence.ActivityWindow(
            ms(oct19, 23),
            ms(oct20, 2, 55),
            ActivityKind.INACTIVE,
        )
        assertTrue(
            SleepEvidence.deriveSleepWindows(
                nowMs(), zone, activityWindows = listOf(inactive),
            ).isEmpty(),
        )
    }

    @Test
    fun healthConnectWinsOverPhoneActivityOnTheSameNight() {
        val session = SleepSession(
            "hc", ms(oct19, 22, 30), ms(oct20, 6, 45), "watch", mapOf("deep" to 90),
        )
        val inactive = SleepEvidence.ActivityWindow(
            ms(oct19, 22), ms(oct20, 7), ActivityKind.INACTIVE,
        )
        val window = SleepEvidence.deriveSleepWindows(
            nowMs(), zone, sessions = listOf(session), activityWindows = listOf(inactive),
        ).single()
        assertEquals(SleepSource.HEALTH_CONNECT, window.source)
    }

    @Test
    fun noEvidenceProducesNoWindows() {
        assertTrue(SleepEvidence.deriveSleepWindows(nowMs(), zone).isEmpty())
    }

    @Test
    fun multipleCompletedNightsAreOrderedAndIndependent() {
        val first = SleepSession("n1", ms(oct18, 23), ms(oct19, 6), "watch")
        val second = SleepSession("n2", ms(oct19, 23), ms(oct20, 6), "watch")
        val windows = SleepEvidence.deriveSleepWindows(
            nowMs(), zone, sessions = listOf(second, first),
        )
        assertEquals(2, windows.size)
        assertTrue(windows[0].startMs < windows[1].startMs)
        assertEquals(first.startMs, windows[0].startMs)
        assertEquals(second.startMs, windows[1].startMs)
    }

    // --- retention / merging ------------------------------------------------

    @Test
    fun pruneDropsEvidenceOlderThanTheRetentionWindow() {
        val oldestNightStart = SleepEvidence.completedNights(nowMs(), zone).first().startMs
        val stale = SleepEvidence.ActivityWindow(
            oldestNightStart - 2 * 60 * MINUTE,
            oldestNightStart - 60 * MINUTE,
            ActivityKind.INACTIVE,
        )
        val fresh = SleepEvidence.ActivityWindow(
            oldestNightStart + 60 * MINUTE,
            oldestNightStart + 120 * MINUTE,
            ActivityKind.INACTIVE,
        )
        val pruned = SleepEvidence.pruneSnapshot(
            SleepEvidence.EvidenceSnapshot(activityWindows = listOf(stale, fresh)),
            nowMs(),
            zone,
        )
        assertEquals(listOf(fresh), pruned.activityWindows)
    }

    @Test
    fun pruneEnforcesHardCaps() {
        val windows = (0 until 120).map { index ->
            SleepEvidence.ActivityWindow(
                ms(oct19, 21) + index * MINUTE,
                ms(oct19, 21) + (index + 1) * MINUTE,
                ActivityKind.INACTIVE,
            )
        }
        val sessions = (0 until 60).map { index ->
            SleepSession("s$index", ms(oct19, 21) + index * MINUTE, ms(oct19, 22) + index * MINUTE, "watch")
        }
        val sleepWindows = (0 until 40).map { index ->
            SleepEvidence.SleepWindow(
                ms(oct19, 22) + index * MINUTE,
                ms(oct19, 23) + index * MINUTE,
                SleepSource.HEALTH_CONNECT,
                SleepConfidence.HIGH,
                SleepWindowEvidence(1, 0),
            )
        }
        val pruned = SleepEvidence.pruneSnapshot(
            SleepEvidence.EvidenceSnapshot(windows, sessions, sleepWindows),
            nowMs(),
            zone,
        )
        assertEquals(SleepEvidence.MAX_ACTIVITY_WINDOWS, pruned.activityWindows.size)
        assertEquals(SleepEvidence.MAX_SLEEP_SESSIONS, pruned.sleepSessions.size)
        assertEquals(SleepEvidence.MAX_SLEEP_WINDOWS, pruned.sleepWindows.size)
    }

    @Test
    fun mergeEvidenceDeduplicatesRepeatedCaptures() {
        val existing = SleepEvidence.EvidenceSnapshot(
            activityWindows = listOf(
                SleepEvidence.ActivityWindow(ms(oct19, 23), ms(oct20, 6), ActivityKind.INACTIVE),
            ),
            sleepSessions = listOf(SleepSession("hc", ms(oct19, 22), ms(oct20, 6), "watch")),
        )
        val merged = SleepEvidence.mergeEvidence(
            existing,
            activityWindows = listOf(
                SleepEvidence.ActivityWindow(ms(oct19, 23), ms(oct20, 6), ActivityKind.INACTIVE),
            ),
            sessions = listOf(SleepSession("hc", ms(oct19, 22), ms(oct20, 6), "watch")),
            nowMs = nowMs(),
            zone = zone,
        )
        assertEquals(1, merged.activityWindows.size)
        assertEquals(1, merged.sleepSessions.size)
    }

    private companion object {
        const val MINUTE = 60_000L
    }
}
