package com.jarvis.wellbeing

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Wire shape of the sleep evidence (#175) and the rules for what may leave the
 * device.
 *
 * The payload is additive to the existing `POST /api/health-connect/sync`
 * request: `sleep_sessions`, `activity_windows`, `sleep_windows`. The server
 * ignores unknown fields today; #194 implements the receiver/migration against
 * this contract. Only derived windows and session summaries are serialized —
 * never a per-event transition stream.
 */
object SleepEvidencePayload {
    private val ISO: DateTimeFormatter = DateTimeFormatter.ISO_OFFSET_DATE_TIME

    fun isoInstant(epochMs: Long, zone: ZoneId): String =
        ISO.format(Instant.ofEpochMilli(epochMs).atZone(zone).toOffsetDateTime())

    fun sleepSessionsJson(
        sessions: List<SleepEvidence.SleepSession>,
        zone: ZoneId,
    ): JSONArray = JSONArray().apply {
        sessions.forEach { session ->
            put(JSONObject().apply {
                put("source_id", session.sourceId)
                put("start_time", isoInstant(session.startMs, zone))
                put("end_time", isoInstant(session.endMs, zone))
                put("source_label", session.sourceLabel)
                if (session.stageMinutes.isNotEmpty()) {
                    put("stage_minutes", stageMinutesJson(session.stageMinutes))
                }
            })
        }
    }

    fun activityWindowsJson(
        windows: List<SleepEvidence.ActivityWindow>,
        zone: ZoneId,
    ): JSONArray = JSONArray().apply {
        windows.forEach { window ->
            put(JSONObject().apply {
                put("start_time", isoInstant(window.startMs, zone))
                put("end_time", isoInstant(window.endMs, zone))
                put("kind", window.kind.wire)
                put("source", SleepEvidence.SleepSource.PHONE_ACTIVITY.wire)
            })
        }
    }

    fun sleepWindowsJson(
        windows: List<SleepEvidence.SleepWindow>,
        zone: ZoneId,
    ): JSONArray = JSONArray().apply {
        windows.forEach { window ->
            put(JSONObject().apply {
                put("start_time", isoInstant(window.startMs, zone))
                put("end_time", isoInstant(window.endMs, zone))
                put("source", window.source.wire)
                put("confidence", window.confidence.wire)
                put("evidence", JSONObject().apply {
                    put("sleep_sessions", window.evidence.sleepSessions)
                    put("activity_gap_minutes", window.evidence.activityGapMinutes)
                    if (window.evidence.stageMinutes.isNotEmpty()) {
                        put("stage_minutes", stageMinutesJson(window.evidence.stageMinutes))
                    }
                })
            })
        }
    }

    private fun stageMinutesJson(minutes: Map<String, Int>): JSONObject = JSONObject().apply {
        for ((key, value) in minutes) {
            if (key in SleepEvidence.STAGE_KEYS && value > 0) put(key, value)
        }
    }
}

/**
 * What the device is allowed to upload for the retained snapshot.
 *
 * Consent is the master gate; a revoked source is omitted rather than sent
 * stale. Activity windows are clipped to the retained night ranges (the only
 * spans sleep inference consumes), which also bounds the request.
 */
object SleepEvidenceUpload {
    data class Upload(
        val sleepSessions: List<SleepEvidence.SleepSession> = emptyList(),
        val activityWindows: List<SleepEvidence.ActivityWindow> = emptyList(),
        val sleepWindows: List<SleepEvidence.SleepWindow> = emptyList(),
    ) {
        val isEmpty: Boolean
            get() = sleepSessions.isEmpty() && activityWindows.isEmpty() && sleepWindows.isEmpty()
    }

    fun select(
        snapshot: SleepEvidence.EvidenceSnapshot,
        consent: Boolean,
        sleepPermission: Boolean,
        usageAccess: Boolean,
        nowMs: Long,
        zone: ZoneId,
    ): Upload {
        if (!consent) return Upload()
        val nights = SleepEvidence.completedNights(nowMs, zone)
        val sessions = if (sleepPermission) snapshot.sleepSessions else emptyList()
        val windows = snapshot.sleepWindows.filter { window ->
            when (window.source) {
                SleepEvidence.SleepSource.HEALTH_CONNECT -> sleepPermission
                SleepEvidence.SleepSource.PHONE_ACTIVITY -> usageAccess
            }
        }
        val activity = if (usageAccess) {
            snapshot.activityWindows.filter { window ->
                nights.any { night -> window.startMs < night.endMs && window.endMs > night.startMs }
            }
        } else {
            emptyList()
        }
        return Upload(sessions, activity, windows)
    }
}
