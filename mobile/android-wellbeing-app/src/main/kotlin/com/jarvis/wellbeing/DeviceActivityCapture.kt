package com.jarvis.wellbeing

import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.SharedPreferences

/**
 * Reads the device-activity transitions the phone already records (#175).
 *
 * Uses the existing Usage Access the app asks for — no new permission and no
 * sensor stream: the sparse screen / keyguard / power / app events are consumed
 * in one pass and only merged activity windows leave this object. A persisted
 * cursor plus the trailing state lets a long night span cross batch boundaries
 * without re-reading the whole 14-day window on every 15-minute job.
 */
internal object DeviceActivityCapture {
    private const val DAY_MS: Long = 24L * 60L * 60L * 1000L

    /** Returns merged activity windows for the window since the last capture. */
    fun capture(
        context: Context,
        prefs: SharedPreferences,
        nowMs: Long = System.currentTimeMillis(),
    ): List<SleepEvidence.ActivityWindow> {
        if (!WellbeingSync.hasUsageAccess(context)) return emptyList()
        val manager = context.getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
            ?: return emptyList()
        val cursor = prefs.getLong(SleepEvidenceSettings.PREF_ACTIVITY_CURSOR_MS, 0L)
        val startMs = if (cursor <= 0L || cursor > nowMs) {
            nowMs - SleepEvidence.RETENTION_DAYS * DAY_MS
        } else {
            cursor
        }
        if (nowMs <= startMs) return emptyList()

        val screenTransitions = ArrayList<SleepEvidence.DeviceTransition>()
        val appTransitions = ArrayList<SleepEvidence.DeviceTransition>()
        try {
            val events: UsageEvents = manager.queryEvents(startMs, nowMs)
            val event = UsageEvents.Event()
            while (events.hasNextEvent()) {
                events.getNextEvent(event)
                SleepEvidence.screenState(event.eventType)?.let {
                    screenTransitions.add(SleepEvidence.DeviceTransition(event.timeStamp, it))
                }
                SleepEvidence.appState(event.eventType)?.let {
                    appTransitions.add(SleepEvidence.DeviceTransition(event.timeStamp, it))
                }
            }
        } catch (_: Exception) {
            // Usage Access can be revoked between the check and the query.
            return emptyList()
        }

        // Screen/power/keyguard state is the real signal; app focus/blur is used
        // only when a device does not expose screen events at all.
        val transitions = if (screenTransitions.isNotEmpty()) screenTransitions else appTransitions
        val timeline = SleepEvidence.activityTimeline(
            transitions = transitions,
            windowStartMs = startMs,
            windowEndMs = nowMs,
            initialState = parseState(prefs.getString(SleepEvidenceSettings.PREF_ACTIVITY_STATE, null)),
            stateSinceMs = prefs
                .getLong(SleepEvidenceSettings.PREF_ACTIVITY_STATE_SINCE_MS, 0L)
                .takeIf { it > 0L },
        )

        prefs.edit()
            .putLong(SleepEvidenceSettings.PREF_ACTIVITY_CURSOR_MS, nowMs)
            .putString(
                SleepEvidenceSettings.PREF_ACTIVITY_STATE,
                timeline.lastState?.name,
            )
            .putLong(
                SleepEvidenceSettings.PREF_ACTIVITY_STATE_SINCE_MS,
                timeline.lastStateSinceMs ?: 0L,
            )
            .apply()
        return timeline.windows
    }

    private fun parseState(raw: String?): SleepEvidence.DeviceActivityState? =
        SleepEvidence.DeviceActivityState.entries.firstOrNull { it.name == raw }
}
