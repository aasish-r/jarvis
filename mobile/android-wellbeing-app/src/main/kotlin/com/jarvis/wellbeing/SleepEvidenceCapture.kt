package com.jarvis.wellbeing

import android.content.Context
import java.time.ZoneId

/**
 * The one capture pass for the sleep-evidence lane (#175):
 *
 * 1. consent gate — paired + explicit on-device toggle, otherwise nothing runs;
 * 2. device activity transitions (stored as merged windows, never raw events);
 * 3. Health Connect sleep sessions (summary only, incremental cursor);
 * 4. derive nightly windows with source + confidence and persist the bounded
 *    14-day snapshot.
 *
 * Both the 15-minute job and a manual sync call this, so evidence exists even
 * when Health Connect is temporarily unavailable (upload waits for the existing
 * Health Connect sync path).
 */
internal object SleepEvidenceCapture {
    /**
     * Runs the capture when consent allows it. Returns true when the pass ran
     * (even if it produced no evidence), false when it was gated off.
     */
    fun captureIfEnabled(context: Context, nowMs: Long = System.currentTimeMillis()): Boolean {
        val prefs = context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
        val paired = !prefs.getString(WellbeingSync.PREF_DEVICE_TOKEN, "").isNullOrEmpty()
        val consent = prefs.getBoolean(SleepEvidenceSettings.PREF_CONSENT, false)
        if (!SleepEvidenceStatus.canCapture(paired, consent)) return false

        val zone = ZoneId.systemDefault()
        val store = SleepEvidenceStore.forContext(context)
        var snapshot = store.snapshot()

        val activity = DeviceActivityCapture.capture(context, prefs, nowMs)
        if (activity.isNotEmpty()) {
            snapshot = SleepEvidence.mergeEvidence(
                snapshot,
                activityWindows = activity,
                nowMs = nowMs,
                zone = zone,
            )
        }

        val sessions = readSleepSessions(context)
        if (sessions.isNotEmpty()) {
            snapshot = SleepEvidence.mergeEvidence(
                snapshot,
                sessions = sessions,
                nowMs = nowMs,
                zone = zone,
            )
        }

        val windows = SleepEvidence.deriveSleepWindows(
            nowMs = nowMs,
            zone = zone,
            sessions = snapshot.sleepSessions,
            activityWindows = snapshot.activityWindows,
        )
        store.save(
            SleepEvidence.pruneSnapshot(
                snapshot.copy(sleepWindows = windows),
                nowMs,
                zone,
            ),
        )
        return true
    }

    private fun readSleepSessions(context: Context): List<SleepEvidence.SleepSession> =
        try {
            HealthConnectApi.sleepSessions(context)
        } catch (_: Exception) {
            // Health Connect can be revoked or unavailable mid-pass; activity
            // evidence still stands and the next pass retries sleep sessions.
            emptyList()
        }
}
