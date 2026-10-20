package com.jarvis.wellbeing

import android.app.usage.UsageEvents
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/**
 * On-device sleep/wake evidence rules for #175.
 *
 * Android-free apart from the `UsageEvents` event-type constants (compile-time
 * ints), so every rule runs under `testDebugUnitTest`:
 *
 * - device-activity transitions become merged active/inactive [ActivityWindow]s;
 * - Health Connect sleep sessions become high-confidence nightly windows;
 * - the longest inactive span inside a night is the phone-activity fallback;
 * - a window is never emitted without evidence and never without a source and
 *   confidence ([SleepWindow] enforces both).
 *
 * Captured source records are transient: only derived windows and Health
 * Connect session summaries are retained (14 local days, see [RETENTION_DAYS]).
 */
object SleepEvidence {
    /** DoD window: evidence for the last 14 days, then delete it. */
    const val RETENTION_DAYS: Int = 14

    /** The night used for sleep derivation: 20:00 local (D-1) → 12:00 local (D). */
    const val NIGHT_START_HOUR: Int = 20
    const val NIGHT_END_HOUR: Int = 12

    /** Spans shorter than this are noise (a 3-minute screen check is not "awake"). */
    const val MIN_ACTIVITY_WINDOW_MS: Long = 5L * 60L * 1000L

    /** Sessions separated by less than this are one sleep period. */
    const val MERGE_GAP_MS: Long = 60L * 60L * 1000L

    /** Minimum inactive span that can be claimed as a phone-inferred night. */
    const val MIN_PHONE_SLEEP_MS: Long = 4L * 60L * 60L * 1000L

    /** At/above this inactive span the phone fallback is `medium` (if uninterrupted). */
    const val MEDIUM_PHONE_SLEEP_MS: Long = 6L * 60L * 60L * 1000L

    /** At/above this Health Connect duration the window is `high` (with stages). */
    const val HIGH_HEALTH_CONNECT_MS: Long = 4L * 60L * 60L * 1000L

    /** Health Connect sessions below this are `low` confidence. */
    const val MEDIUM_HEALTH_CONNECT_MS: Long = 3L * 60L * 60L * 1000L

    /** An active interruption longer than this makes a phone window `low`. */
    const val MAX_ACTIVE_INTERRUPTION_MS: Long = 15L * 60L * 1000L

    /** Bounds that keep a pathological device from growing the store. */
    const val MAX_ACTIVITY_WINDOWS: Int = 96
    const val MAX_SLEEP_SESSIONS: Int = 48
    const val MAX_SLEEP_WINDOWS: Int = 28

    /** Canonical Health Connect stage keys used in the payload and store. */
    val STAGE_KEYS: List<String> = listOf(
        "awake", "sleeping", "light", "deep", "rem", "out_of_bed", "unknown",
    )

    // --- Device activity transitions ---------------------------------------

    enum class DeviceActivityState { ACTIVE, INACTIVE }

    data class DeviceTransition(val atMs: Long, val state: DeviceActivityState)

    enum class ActivityKind(val wire: String) { ACTIVE("active"), INACTIVE("inactive") }

    data class ActivityWindow(val startMs: Long, val endMs: Long, val kind: ActivityKind) {
        val durationMs: Long get() = endMs - startMs
    }

    /**
     * Maps a `UsageEvents` type to the device's activity state. Screen, device
     * power and keyguard events are the reliable signal; app focus/blur is only
     * used as the fallback when a window carries no screen events at all.
     */
    fun screenState(eventType: Int): DeviceActivityState? = when (eventType) {
        UsageEvents.Event.SCREEN_INTERACTIVE -> DeviceActivityState.ACTIVE
        UsageEvents.Event.KEYGUARD_HIDDEN -> DeviceActivityState.ACTIVE
        UsageEvents.Event.DEVICE_STARTUP -> DeviceActivityState.ACTIVE
        UsageEvents.Event.SCREEN_NON_INTERACTIVE -> DeviceActivityState.INACTIVE
        UsageEvents.Event.KEYGUARD_SHOWN -> DeviceActivityState.INACTIVE
        UsageEvents.Event.DEVICE_SHUTDOWN -> DeviceActivityState.INACTIVE
        else -> null
    }

    /** App foreground/background as a weaker fallback signal. */
    fun appState(eventType: Int): DeviceActivityState? = when (eventType) {
        UsageEvents.Event.MOVE_TO_FOREGROUND -> DeviceActivityState.ACTIVE
        UsageEvents.Event.MOVE_TO_BACKGROUND -> DeviceActivityState.INACTIVE
        else -> null
    }

    data class ActivityTimeline(
        val windows: List<ActivityWindow>,
        val lastState: DeviceActivityState?,
        val lastStateSinceMs: Long?,
    )

    /**
     * Turns a transition stream into bounded activity windows.
     *
     * [initialState]/[stateSinceMs] carry the previous capture's trailing state
     * across the cursor boundary, so a long night span is not lost just because
     * it started before this query window. Spans below [minWindowMs] are dropped
     * and adjacent same-state spans are merged.
     */
    fun activityTimeline(
        transitions: List<DeviceTransition>,
        windowStartMs: Long,
        windowEndMs: Long,
        initialState: DeviceActivityState? = null,
        stateSinceMs: Long? = null,
        minWindowMs: Long = MIN_ACTIVITY_WINDOW_MS,
    ): ActivityTimeline {
        if (windowEndMs <= windowStartMs) {
            return ActivityTimeline(emptyList(), initialState, stateSinceMs)
        }
        val sorted = transitions
            .filter { it.atMs in windowStartMs..windowEndMs }
            .sortedBy { it.atMs }

        var state = initialState
        var boundary = if (initialState == null) windowStartMs else {
            maxOf(windowStartMs, stateSinceMs ?: windowStartMs)
        }
        var lastState = initialState
        var lastStateSince = if (initialState == null) null else boundary
        val spans = ArrayList<ActivityWindow>()

        fun closeAt(endMs: Long) {
            val current = state ?: return
            val start = maxOf(boundary, windowStartMs)
            val end = minOf(endMs, windowEndMs)
            if (end > start) {
                spans.add(ActivityWindow(start, end, kindFor(current)))
            }
        }

        for (transition in sorted) {
            closeAt(transition.atMs)
            state = transition.state
            lastState = transition.state
            lastStateSince = transition.atMs
            boundary = transition.atMs
        }
        closeAt(windowEndMs)

        val merged = ArrayList<ActivityWindow>()
        for (raw in spans) {
            val previous = merged.lastOrNull()
            if (previous != null && previous.kind == raw.kind) {
                merged[merged.lastIndex] = previous.copy(endMs = maxOf(previous.endMs, raw.endMs))
            } else {
                merged.add(raw)
            }
        }
        return ActivityTimeline(
            windows = merged.filter { it.durationMs >= minWindowMs },
            lastState = lastState,
            lastStateSinceMs = lastStateSince,
        )
    }

    // --- Nights -------------------------------------------------------------

    /** A completed local night used as the derivation bucket. */
    data class Night(val date: LocalDate, val startMs: Long, val endMs: Long)

    /**
     * Completed nights ending on each of the last [count] local dates, oldest
     * first. A night is only included once its 12:00 end is in the past, so a
     * partial night is never claimed.
     */
    fun completedNights(
        nowMs: Long,
        zone: ZoneId,
        count: Int = RETENTION_DAYS,
        startHour: Int = NIGHT_START_HOUR,
        endHour: Int = NIGHT_END_HOUR,
    ): List<Night> {
        if (count <= 0) return emptyList()
        val today = Instant.ofEpochMilli(nowMs).atZone(zone).toLocalDate()
        val nights = ArrayList<Night>()
        var back = 0L
        while (nights.size < count && back <= count + 1L) {
            val date = today.minusDays(back)
            val start = date.minusDays(1).atTime(startHour, 0).atZone(zone).toInstant().toEpochMilli()
            val end = date.atTime(endHour, 0).atZone(zone).toInstant().toEpochMilli()
            if (end <= nowMs) {
                nights.add(Night(date, start, end))
            }
            back++
        }
        nights.reverse()
        return nights
    }

    // --- Sleep windows ------------------------------------------------------

    enum class SleepSource(val wire: String) {
        HEALTH_CONNECT("health_connect"),
        PHONE_ACTIVITY("phone_activity"),
    }

    enum class SleepConfidence(val wire: String) {
        HIGH("high"),
        MEDIUM("medium"),
        LOW("low");

        companion object {
            /** Unknown values fall back to the honest lowest confidence. */
            fun fromWire(value: String?): SleepConfidence =
                entries.firstOrNull { it.wire == value } ?: LOW
        }
    }

    /** A Health Connect sleep session summary: never stage-level raw records. */
    data class SleepSession(
        val sourceId: String,
        val startMs: Long,
        val endMs: Long,
        val sourceLabel: String,
        val stageMinutes: Map<String, Int> = emptyMap(),
    )

    data class SleepWindowEvidence(
        val sleepSessions: Int,
        val activityGapMinutes: Int,
        val stageMinutes: Map<String, Int> = emptyMap(),
    )

    /** A derived nightly sleep/wake window. Source and confidence are mandatory. */
    data class SleepWindow(
        val startMs: Long,
        val endMs: Long,
        val source: SleepSource,
        val confidence: SleepConfidence,
        val evidence: SleepWindowEvidence,
    )

    /** Everything retained on device between syncs. */
    data class EvidenceSnapshot(
        val activityWindows: List<ActivityWindow> = emptyList(),
        val sleepSessions: List<SleepSession> = emptyList(),
        val sleepWindows: List<SleepWindow> = emptyList(),
    ) {
        val isEmpty: Boolean
            get() = activityWindows.isEmpty() && sleepSessions.isEmpty() && sleepWindows.isEmpty()
    }

    /**
     * Derives one nightly window for each completed night that has evidence.
     * Health Connect wins over the phone fallback (Ruling 11 source priority);
     * a night with neither yields nothing — no fabricated sleep.
     */
    fun deriveSleepWindows(
        nowMs: Long,
        zone: ZoneId,
        sessions: List<SleepSession> = emptyList(),
        activityWindows: List<ActivityWindow> = emptyList(),
        retentionDays: Int = RETENTION_DAYS,
    ): List<SleepWindow> {
        val nights = completedNights(nowMs, zone, retentionDays)
        if (nights.isEmpty()) return emptyList()

        val sessionsByNight = HashMap<Long, MutableList<SleepSession>>()
        for (session in sessions) {
            var best: Night? = null
            var bestOverlap = 0L
            for (night in nights) {
                val overlap = overlapMs(session.startMs, session.endMs, night.startMs, night.endMs)
                if (overlap > bestOverlap) {
                    bestOverlap = overlap
                    best = night
                }
            }
            if (best != null) {
                sessionsByNight.getOrPut(best.date.toEpochDay()) { ArrayList() }.add(session)
            }
        }

        val windows = ArrayList<SleepWindow>()
        for (night in nights) {
            val nightSessions = sessionsByNight[night.date.toEpochDay()].orEmpty()
            val healthConnect = healthConnectWindow(nightSessions)
            if (healthConnect != null) {
                windows.add(healthConnect)
            } else {
                phoneActivityWindow(night, activityWindows)?.let(windows::add)
            }
        }
        return windows.sortedBy { it.startMs }
    }

    private fun healthConnectWindow(sessions: List<SleepSession>): SleepWindow? {
        if (sessions.isEmpty()) return null
        val sorted = sessions.sortedBy { it.startMs }
        val clusters = ArrayList<MutableList<SleepSession>>()
        for (session in sorted) {
            val current = clusters.lastOrNull()
            val previous = current?.lastOrNull()
            if (current != null && previous != null &&
                session.startMs - previous.endMs < MERGE_GAP_MS
            ) {
                current.add(session)
            } else {
                clusters.add(mutableListOf(session))
            }
        }
        val best = clusters.maxByOrNull { cluster ->
            cluster.sumOf { it.endMs - it.startMs }
        } ?: return null
        val start = best.minOf { it.startMs }
        val end = best.maxOf { it.endMs }
        val duration = end - start
        val stages = mergeStageMinutes(best)
        val confidence = when {
            duration >= HIGH_HEALTH_CONNECT_MS && stages.isNotEmpty() -> SleepConfidence.HIGH
            duration >= MEDIUM_HEALTH_CONNECT_MS || stages.isNotEmpty() -> SleepConfidence.MEDIUM
            else -> SleepConfidence.LOW
        }
        return SleepWindow(
            startMs = start,
            endMs = end,
            source = SleepSource.HEALTH_CONNECT,
            confidence = confidence,
            evidence = SleepWindowEvidence(
                sleepSessions = best.size,
                activityGapMinutes = 0,
                stageMinutes = stages,
            ),
        )
    }

    private fun phoneActivityWindow(night: Night, windows: List<ActivityWindow>): SleepWindow? {
        if (windows.isEmpty()) return null
        val candidates = windows.mapNotNull { window ->
            if (window.kind != ActivityKind.INACTIVE) return@mapNotNull null
            val start = maxOf(window.startMs, night.startMs)
            val end = minOf(window.endMs, night.endMs)
            if (end - start < MIN_PHONE_SLEEP_MS) return@mapNotNull null
            Triple(window, start, end)
        }
        val candidate = candidates.maxByOrNull { it.third - it.second } ?: return null
        val start = candidate.second
        val end = candidate.third
        val duration = end - start
        val interrupted = windows.any { window ->
            window.kind == ActivityKind.ACTIVE &&
                overlapMs(window.startMs, window.endMs, start, end) > MAX_ACTIVE_INTERRUPTION_MS
        }
        val confidence = when {
            duration >= MEDIUM_PHONE_SLEEP_MS && !interrupted -> SleepConfidence.MEDIUM
            else -> SleepConfidence.LOW
        }
        return SleepWindow(
            startMs = start,
            endMs = end,
            source = SleepSource.PHONE_ACTIVITY,
            confidence = confidence,
            evidence = SleepWindowEvidence(
                sleepSessions = 0,
                activityGapMinutes = (duration / 60_000L).toInt(),
            ),
        )
    }

    private fun mergeStageMinutes(sessions: List<SleepSession>): Map<String, Int> {
        val merged = HashMap<String, Int>()
        for (session in sessions) {
            for ((key, minutes) in session.stageMinutes) {
                if (minutes <= 0) continue
                merged[key] = (merged[key] ?: 0) + minutes
            }
        }
        return merged.toSortedMap()
    }

    // --- Retention ----------------------------------------------------------

    /**
     * Adds newly captured evidence to the retained snapshot, de-duplicating by
     * identity before pruning. Re-capturing the same transitions or sessions
     * (cursor overlap, manual sync after an automatic one) is a no-op.
     */
    fun mergeEvidence(
        existing: EvidenceSnapshot,
        activityWindows: List<ActivityWindow> = emptyList(),
        sessions: List<SleepSession> = emptyList(),
        nowMs: Long,
        zone: ZoneId,
        retentionDays: Int = RETENTION_DAYS,
    ): EvidenceSnapshot {
        val mergedActivity = LinkedHashMap<String, ActivityWindow>()
        for (window in existing.activityWindows + activityWindows) {
            mergedActivity[windowKey(window)] = window
        }
        val mergedSessions = LinkedHashMap<String, SleepSession>()
        for (session in existing.sleepSessions + sessions) {
            mergedSessions[sessionKey(session)] = session
        }
        val merged = EvidenceSnapshot(
            activityWindows = mergedActivity.values.sortedBy { it.startMs },
            sleepSessions = mergedSessions.values.sortedBy { it.startMs },
            sleepWindows = existing.sleepWindows,
        )
        return pruneSnapshot(merged, nowMs, zone, retentionDays)
    }

    private fun windowKey(window: ActivityWindow): String =
        "${window.startMs}:${window.endMs}:${window.kind.wire}"

    private fun sessionKey(session: SleepSession): String =
        "${session.sourceId}:${session.startMs}:${session.endMs}"


    /** Drops evidence outside the retained [retentionDays] and enforces the caps. */
    fun pruneSnapshot(
        snapshot: EvidenceSnapshot,
        nowMs: Long,
        zone: ZoneId,
        retentionDays: Int = RETENTION_DAYS,
    ): EvidenceSnapshot {
        val oldestNightStart = completedNights(nowMs, zone, retentionDays).firstOrNull()?.startMs
            ?: (nowMs - retentionDays * 24L * 60L * 60L * 1000L)
        val activity = snapshot.activityWindows
            .filter { it.endMs >= oldestNightStart }
            .sortedBy { it.startMs }
            .takeLast(MAX_ACTIVITY_WINDOWS)
        val sessions = snapshot.sleepSessions
            .filter { it.endMs >= oldestNightStart }
            .sortedBy { it.startMs }
            .takeLast(MAX_SLEEP_SESSIONS)
        val windows = snapshot.sleepWindows
            .filter { it.endMs >= oldestNightStart }
            .sortedBy { it.startMs }
            .takeLast(MAX_SLEEP_WINDOWS)
        return EvidenceSnapshot(activity, sessions, windows)
    }

    private fun kindFor(state: DeviceActivityState): ActivityKind = when (state) {
        DeviceActivityState.ACTIVE -> ActivityKind.ACTIVE
        DeviceActivityState.INACTIVE -> ActivityKind.INACTIVE
    }

    private fun overlapMs(aStart: Long, aEnd: Long, bStart: Long, bEnd: Long): Long =
        (minOf(aEnd, bEnd) - maxOf(aStart, bStart)).coerceAtLeast(0L)

    /** The canonical stage key for a Health Connect stage type. */
    fun stageKey(stage: Int): String = when (stage) {
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_AWAKE -> "awake"
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_SLEEPING -> "sleeping"
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_LIGHT -> "light"
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_DEEP -> "deep"
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_REM -> "rem"
        androidx.health.connect.client.records.SleepSessionRecord.STAGE_TYPE_OUT_OF_BED -> "out_of_bed"
        else -> "unknown"
    }
}
