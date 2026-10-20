package com.jarvis.wellbeing

import android.content.Context
import com.jarvis.wellbeing.SleepEvidence.EvidenceSnapshot
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * File-backed store for the retained sleep evidence (#175).
 *
 * One small JSON document in app-private `filesDir` — not Room, so the offline
 * cache's schema/version is untouched. The store can only hold derived windows
 * and Health Connect session summaries (never raw transitions), is pruned to
 * 14 days by the capture layer, and degrades to "no evidence" on a corrupt or
 * missing file instead of crashing.
 */
internal class SleepEvidenceStore(private val file: File) {

    /** The retained evidence, or an empty snapshot when the store is unreadable. */
    @Synchronized
    fun snapshot(): EvidenceSnapshot {
        if (!file.isFile) return EvidenceSnapshot()
        return try {
            decode(JSONObject(file.readText(Charsets.UTF_8)))
        } catch (_: Exception) {
            EvidenceSnapshot()
        }
    }

    /** Replaces the retained evidence; a partial write can never be read back. */
    @Synchronized
    fun save(snapshot: EvidenceSnapshot) {
        val parent = file.parentFile
        if (parent != null && !parent.isDirectory) parent.mkdirs()
        val temp = File(file.path + ".tmp")
        try {
            temp.writeText(encode(snapshot).toString(), Charsets.UTF_8)
            if (!temp.renameTo(file)) {
                file.writeText(temp.readText(Charsets.UTF_8), Charsets.UTF_8)
                temp.delete()
            }
        } catch (_: Exception) {
            temp.delete()
        }
    }

    /** Withdrawing consent deletes the retained evidence. */
    @Synchronized
    fun clear() {
        file.delete()
        File(file.path + ".tmp").delete()
    }

    private fun encode(snapshot: EvidenceSnapshot): JSONObject = JSONObject().apply {
        put("version", VERSION)
        put("activity_windows", JSONArray().apply {
            snapshot.activityWindows.forEach { window ->
                put(JSONObject().apply {
                    put("start_ms", window.startMs)
                    put("end_ms", window.endMs)
                    put("kind", window.kind.wire)
                })
            }
        })
        put("sleep_sessions", JSONArray().apply {
            snapshot.sleepSessions.forEach { session ->
                put(JSONObject().apply {
                    put("source_id", session.sourceId)
                    put("start_ms", session.startMs)
                    put("end_ms", session.endMs)
                    put("source_label", session.sourceLabel)
                    put("stage_minutes", stageJson(session.stageMinutes))
                })
            }
        })
        put("sleep_windows", JSONArray().apply {
            snapshot.sleepWindows.forEach { window ->
                put(JSONObject().apply {
                    put("start_ms", window.startMs)
                    put("end_ms", window.endMs)
                    put("source", window.source.wire)
                    put("confidence", window.confidence.wire)
                    put("evidence", JSONObject().apply {
                        put("sleep_sessions", window.evidence.sleepSessions)
                        put("activity_gap_minutes", window.evidence.activityGapMinutes)
                        put("stage_minutes", stageJson(window.evidence.stageMinutes))
                    })
                })
            }
        })
    }

    private fun decode(root: JSONObject): EvidenceSnapshot {
        val activity = ArrayList<SleepEvidence.ActivityWindow>()
        val activityJson = root.optJSONArray("activity_windows")
        if (activityJson != null) {
            for (index in 0 until activityJson.length()) {
                val row = activityJson.optJSONObject(index) ?: continue
                val start = row.optLong("start_ms", -1L)
                val end = row.optLong("end_ms", -1L)
                if (start < 0L || end <= start) continue
                val kind = when (row.optString("kind")) {
                    SleepEvidence.ActivityKind.ACTIVE.wire -> SleepEvidence.ActivityKind.ACTIVE
                    SleepEvidence.ActivityKind.INACTIVE.wire -> SleepEvidence.ActivityKind.INACTIVE
                    else -> continue
                }
                activity.add(SleepEvidence.ActivityWindow(start, end, kind))
            }
        }

        val sessions = ArrayList<SleepEvidence.SleepSession>()
        val sessionJson = root.optJSONArray("sleep_sessions")
        if (sessionJson != null) {
            for (index in 0 until sessionJson.length()) {
                val row = sessionJson.optJSONObject(index) ?: continue
                val sourceId = row.optString("source_id")
                val start = row.optLong("start_ms", -1L)
                val end = row.optLong("end_ms", -1L)
                if (sourceId.isEmpty() || start < 0L || end <= start) continue
                sessions.add(
                    SleepEvidence.SleepSession(
                        sourceId = sourceId,
                        startMs = start,
                        endMs = end,
                        sourceLabel = row.optString("source_label"),
                        stageMinutes = stageMinutes(row.optJSONObject("stage_minutes")),
                    ),
                )
            }
        }

        val windows = ArrayList<SleepEvidence.SleepWindow>()
        val windowJson = root.optJSONArray("sleep_windows")
        if (windowJson != null) {
            for (index in 0 until windowJson.length()) {
                val row = windowJson.optJSONObject(index) ?: continue
                val start = row.optLong("start_ms", -1L)
                val end = row.optLong("end_ms", -1L)
                if (start < 0L || end <= start) continue
                val source = when (row.optString("source")) {
                    SleepEvidence.SleepSource.HEALTH_CONNECT.wire ->
                        SleepEvidence.SleepSource.HEALTH_CONNECT
                    SleepEvidence.SleepSource.PHONE_ACTIVITY.wire ->
                        SleepEvidence.SleepSource.PHONE_ACTIVITY
                    else -> continue
                }
                val evidence = row.optJSONObject("evidence") ?: JSONObject()
                windows.add(
                    SleepEvidence.SleepWindow(
                        startMs = start,
                        endMs = end,
                        source = source,
                        confidence = SleepEvidence.SleepConfidence.fromWire(
                            row.optString("confidence"),
                        ),
                        evidence = SleepEvidence.SleepWindowEvidence(
                            sleepSessions = evidence.optInt("sleep_sessions", 0).coerceAtLeast(0),
                            activityGapMinutes = evidence
                                .optInt("activity_gap_minutes", 0)
                                .coerceAtLeast(0),
                            stageMinutes = stageMinutes(evidence.optJSONObject("stage_minutes")),
                        ),
                    ),
                )
            }
        }
        return EvidenceSnapshot(activity, sessions, windows)
    }

    private fun stageJson(minutes: Map<String, Int>): JSONObject = JSONObject().apply {
        for ((key, value) in minutes) {
            if (key in SleepEvidence.STAGE_KEYS && value > 0) put(key, value)
        }
    }

    private fun stageMinutes(json: JSONObject?): Map<String, Int> {
        if (json == null) return emptyMap()
        val out = HashMap<String, Int>()
        for (key in SleepEvidence.STAGE_KEYS) {
            val minutes = json.optInt(key, 0)
            if (minutes > 0) out[key] = minutes
        }
        return out
    }

    companion object {
        const val FILE_NAME = "sleep-evidence.json"
        private const val VERSION = 1

        fun forContext(context: Context): SleepEvidenceStore =
            SleepEvidenceStore(File(context.filesDir, FILE_NAME))
    }
}
