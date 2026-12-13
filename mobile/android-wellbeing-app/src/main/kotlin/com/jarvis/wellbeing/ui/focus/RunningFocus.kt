package com.jarvis.wellbeing.ui.focus

import org.json.JSONObject
import java.time.OffsetDateTime

/**
 * The Focus session running now, as the header chip shows it (#577 AC7, G5):
 * "● Focusing mm:ss · Finish". Read from `running` in
 * `GET /api/mental/pause/context` (the device-token focus read the pause
 * already uses) when its source is `session`, the same `in_progress` block the
 * web chip and Jarvis call running; the clock counts up (elapsed). Finish posts `POST /api/planner/focus-sessions/{slotId}/finish`.
 */
data class RunningFocus(
    val slotId: String,
    val title: String,
    val startedAtMs: Long,
) {
    companion object {
        /** The running window of a pause-context body, or null when none runs. */
        fun parse(json: String): RunningFocus? {
            val root = runCatching { JSONObject(json) }.getOrNull() ?: return null
            val running = root.optJSONObject("running") ?: return null
            // Only the running session (`in_progress`) is the one Finish ends;
            // a planned block covering now pauses apps but shows no chip.
            if (running.optString("source") != "session") return null
            val id = running.optString("time_block_id").takeIf { it.isNotBlank() } ?: return null
            val startsAt = running.optString("starts_at").takeIf { it.isNotBlank() } ?: return null
            val startedAtMs = runCatching {
                OffsetDateTime.parse(startsAt).toInstant().toEpochMilli()
            }.getOrNull() ?: return null
            val title = running.optString("title").trim().ifEmpty { "Focus" }
            return RunningFocus(slotId = id, title = title, startedAtMs = startedAtMs)
        }

        /**
         * Elapsed time as "mm:ss", or "h:mm:ss" past an hour. A start in the
         * future (clock skew) reads as 00:00 rather than a negative timer.
         */
        fun elapsedLabel(startedAtMs: Long, nowMs: Long): String {
            val total = ((nowMs - startedAtMs).coerceAtLeast(0L)) / 1000L
            val hours = total / 3600
            val minutes = (total % 3600) / 60
            val seconds = total % 60
            return if (hours > 0) {
                "%d:%02d:%02d".format(hours, minutes, seconds)
            } else {
                "%02d:%02d".format(minutes, seconds)
            }
        }
    }
}
