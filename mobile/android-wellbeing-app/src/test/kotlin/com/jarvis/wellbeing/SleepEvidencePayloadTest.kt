package com.jarvis.wellbeing

import com.jarvis.wellbeing.SleepEvidence.ActivityKind
import com.jarvis.wellbeing.SleepEvidence.SleepConfidence
import com.jarvis.wellbeing.SleepEvidence.SleepSession
import com.jarvis.wellbeing.SleepEvidence.SleepSource
import com.jarvis.wellbeing.SleepEvidence.SleepWindow
import com.jarvis.wellbeing.SleepEvidence.SleepWindowEvidence
import java.time.LocalDate
import java.time.ZoneId
import org.json.JSONArray
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pins the additive `POST /api/health-connect/sync` fields #194 will consume:
 * field names, ISO instants with the device offset, stage minutes, and the rule
 * that only derived windows/summaries — never a raw transition stream — leave
 * the device.
 */
class SleepEvidencePayloadTest {
    private val zone: ZoneId = ZoneId.of("Asia/Kolkata")
    private val oct19: LocalDate = LocalDate.of(2026, 10, 19)
    private val oct20: LocalDate = LocalDate.of(2026, 10, 20)

    private fun ms(date: LocalDate, hour: Int, minute: Int = 0): Long =
        date.atTime(hour, minute).atZone(zone).toInstant().toEpochMilli()

    @Test
    fun isoInstantKeepsTheDeviceOffset() {
        assertEquals(
            "2026-10-19T22:30:00+05:30",
            SleepEvidencePayload.isoInstant(ms(oct19, 22, 30), zone),
        )
        assertEquals(
            "2026-10-19T17:00:00Z",
            SleepEvidencePayload.isoInstant(ms(oct19, 22, 30), ZoneId.of("UTC")),
        )
    }

    @Test
    fun sleepSessionsCarrySummaryOnly() {
        val json = SleepEvidencePayload.sleepSessionsJson(
            listOf(
                SleepSession(
                    sourceId = "hc-1",
                    startMs = ms(oct19, 22, 30),
                    endMs = ms(oct20, 6, 45),
                    sourceLabel = "com.google.android.apps.healthdata",
                    stageMinutes = mapOf("deep" to 95, "light" to 210),
                ),
            ),
            zone,
        )
        assertEquals(1, json.length())
        val row = json.getJSONObject(0)
        assertEquals("hc-1", row.getString("source_id"))
        assertEquals("2026-10-19T22:30:00+05:30", row.getString("start_time"))
        assertEquals("2026-10-20T06:45:00+05:30", row.getString("end_time"))
        assertEquals("com.google.android.apps.healthdata", row.getString("source_label"))
        assertEquals(95, row.getJSONObject("stage_minutes").getInt("deep"))
        assertEquals(210, row.getJSONObject("stage_minutes").getInt("light"))
        // No raw stage records / event stream on the wire.
        assertFalse(row.has("stages"))
    }

    @Test
    fun activityWindowsCarryDerivedSpansOnly() {
        val json = SleepEvidencePayload.activityWindowsJson(
            listOf(
                SleepEvidence.ActivityWindow(
                    ms(oct19, 22, 10),
                    ms(oct20, 6, 40),
                    ActivityKind.INACTIVE,
                ),
            ),
            zone,
        )
        val row = json.getJSONObject(0)
        assertEquals("2026-10-19T22:10:00+05:30", row.getString("start_time"))
        assertEquals("2026-10-20T06:40:00+05:30", row.getString("end_time"))
        assertEquals("inactive", row.getString("kind"))
        assertEquals("phone_activity", row.getString("source"))
        assertFalse(row.has("events"))
    }

    @Test
    fun sleepWindowsCarrySourceConfidenceAndEvidence() {
        val json = SleepEvidencePayload.sleepWindowsJson(
            listOf(
                SleepWindow(
                    startMs = ms(oct19, 22, 30),
                    endMs = ms(oct20, 6, 45),
                    source = SleepSource.HEALTH_CONNECT,
                    confidence = SleepConfidence.HIGH,
                    evidence = SleepWindowEvidence(
                        sleepSessions = 1,
                        activityGapMinutes = 495,
                        stageMinutes = mapOf("deep" to 95, "light" to 210),
                    ),
                ),
            ),
            zone,
        )
        val row = json.getJSONObject(0)
        assertEquals("health_connect", row.getString("source"))
        assertEquals("high", row.getString("confidence"))
        val evidence = row.getJSONObject("evidence")
        assertEquals(1, evidence.getInt("sleep_sessions"))
        assertEquals(495, evidence.getInt("activity_gap_minutes"))
        assertEquals(95, evidence.getJSONObject("stage_minutes").getInt("deep"))
    }

    @Test
    fun labelsAreJsonEscaped() {
        val json = SleepEvidencePayload.sleepSessionsJson(
            listOf(
                SleepSession(
                    sourceId = "id\"1",
                    startMs = ms(oct19, 22),
                    endMs = ms(oct20, 6),
                    sourceLabel = "watch \"night\"",
                ),
            ),
            zone,
        )
        val row = json.getJSONObject(0)
        assertEquals("id\"1", row.getString("source_id"))
        assertEquals("watch \"night\"", row.getString("source_label"))
    }

    @Test
    fun emptyListsSerializeAsEmptyArrays() {
        assertEquals(
            0,
            SleepEvidencePayload.sleepSessionsJson(emptyList(), zone).length(),
        )
        assertEquals(
            0,
            SleepEvidencePayload.activityWindowsJson(emptyList(), zone).length(),
        )
        assertEquals(
            0,
            SleepEvidencePayload.sleepWindowsJson(emptyList(), zone).length(),
        )
        assertTrue(SleepEvidencePayload.activityWindowsJson(emptyList(), zone) is JSONArray)
    }

    // --- upload selection ---------------------------------------------------

    private fun snapshot(): SleepEvidence.EvidenceSnapshot = SleepEvidence.EvidenceSnapshot(
        activityWindows = listOf(
            SleepEvidence.ActivityWindow(
                ms(oct19, 23),
                ms(oct20, 6, 30),
                ActivityKind.INACTIVE,
            ),
            // Spans after the 12:00 end of the night do not belong in the
            // nightly evidence request.
            SleepEvidence.ActivityWindow(
                ms(oct20, 13),
                ms(oct20, 14),
                ActivityKind.ACTIVE,
            ),
        ),
        sleepSessions = listOf(SleepSession("hc", ms(oct19, 22), ms(oct20, 6), "watch")),
        sleepWindows = listOf(
            SleepWindow(
                ms(oct19, 22),
                ms(oct20, 6),
                SleepSource.HEALTH_CONNECT,
                SleepConfidence.HIGH,
                SleepWindowEvidence(1, 0),
            ),
        ),
    )

    @Test
    fun consentOffUploadsNothing() {
        val upload = SleepEvidenceUpload.select(
            snapshot(), consent = false, sleepPermission = true, usageAccess = true,
            nowMs = ms(oct20, 18), zone = zone,
        )
        assertTrue(upload.isEmpty)
    }

    @Test
    fun consentOnIncludesEverythingRetained() {
        val upload = SleepEvidenceUpload.select(
            snapshot(), consent = true, sleepPermission = true, usageAccess = true,
            nowMs = ms(oct20, 18), zone = zone,
        )
        assertFalse(upload.isEmpty)
        assertEquals(1, upload.sleepSessions.size)
        assertEquals(1, upload.sleepWindows.size)
        assertEquals(1, upload.activityWindows.size)
    }

    @Test
    fun revokedSleepPermissionOmitsHealthConnectEvidence() {
        val upload = SleepEvidenceUpload.select(
            snapshot(), consent = true, sleepPermission = false, usageAccess = true,
            nowMs = ms(oct20, 18), zone = zone,
        )
        assertTrue(upload.sleepSessions.isEmpty())
        assertTrue(upload.sleepWindows.isEmpty())
        assertEquals(1, upload.activityWindows.size)
    }

    @Test
    fun revokedUsageAccessOmitsPhoneActivityEvidence() {
        val upload = SleepEvidenceUpload.select(
            snapshot(), consent = true, sleepPermission = true, usageAccess = false,
            nowMs = ms(oct20, 18), zone = zone,
        )
        assertEquals(1, upload.sleepSessions.size)
        assertEquals(1, upload.sleepWindows.size)
        assertTrue(upload.activityWindows.isEmpty())
    }

    @Test
    fun phoneActivityWindowsAreClippedToRetainedNights() {
        val upload = SleepEvidenceUpload.select(
            SleepEvidence.EvidenceSnapshot(
                activityWindows = listOf(
                    SleepEvidence.ActivityWindow(
                        ms(oct19, 20),
                        ms(oct19, 21),
                        ActivityKind.ACTIVE,
                    ),
                    SleepEvidence.ActivityWindow(
                        ms(oct20, 13),
                        ms(oct20, 14),
                        ActivityKind.ACTIVE,
                    ),
                ),
            ),
            consent = true,
            sleepPermission = true,
            usageAccess = true,
            nowMs = ms(oct20, 18),
            zone = zone,
        )
        // The 13:00 span is after the night window; the 20:00 span is inside.
        assertEquals(1, upload.activityWindows.size)
        assertEquals(ms(oct19, 20), upload.activityWindows.single().startMs)
    }
}
