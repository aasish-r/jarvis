package com.jarvis.wellbeing

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Preference keys for the on-device sleep-evidence lane (#175). */
object SleepEvidenceSettings {
    /** Explicit consent, default OFF. Nothing is read or uploaded while false. */
    const val PREF_CONSENT = "sleep_evidence_enabled"

    /** Incremental Health Connect sleep-session read cursor (ISO instant). */
    const val PREF_SLEEP_CURSOR = "health_connect_sleep_cursor"

    /** Device-activity query cursor (epoch ms) and trailing state across batches. */
    const val PREF_ACTIVITY_CURSOR_MS = "sleep_activity_cursor_ms"
    const val PREF_ACTIVITY_STATE = "sleep_activity_state"
    const val PREF_ACTIVITY_STATE_SINCE_MS = "sleep_activity_state_since_ms"
}

/**
 * Pure rules and copy for the Sleep evidence card. The screen and the capture
 * path both take their decisions from here so "no silent collection" is a
 * tested rule rather than UI convention.
 */
object SleepEvidenceStatus {
    private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

    enum class Mode {
        OFF,
        UNPAIRED,
        PERMISSION_NEEDED,
        HEALTH_CONNECT_AND_ACTIVITY,
        PHONE_ACTIVITY_ONLY,
        HEALTH_CONNECT_ONLY,
    }

    fun mode(
        paired: Boolean,
        consent: Boolean,
        usageAccess: Boolean,
        healthConnectAvailable: Boolean,
        sleepPermission: Boolean,
    ): Mode {
        if (!paired) return Mode.UNPAIRED
        if (!consent) return Mode.OFF
        val healthConnect = healthConnectAvailable && sleepPermission
        return when {
            usageAccess && healthConnect -> Mode.HEALTH_CONNECT_AND_ACTIVITY
            usageAccess -> Mode.PHONE_ACTIVITY_ONLY
            healthConnect -> Mode.HEALTH_CONNECT_ONLY
            else -> Mode.PERMISSION_NEEDED
        }
    }

    fun summary(mode: Mode): String = when (mode) {
        Mode.OFF -> "Off"
        Mode.UNPAIRED -> "Pair Jarvis first"
        Mode.PERMISSION_NEEDED -> "Permission needed"
        Mode.HEALTH_CONNECT_AND_ACTIVITY -> "Phone activity + Health Connect sleep"
        Mode.PHONE_ACTIVITY_ONLY -> "Phone activity only"
        Mode.HEALTH_CONNECT_ONLY -> "Health Connect sleep only"
    }

    /** Consent copy: what is read, and that only derived evidence is uploaded. */
    fun consentCopy(): String =
        "Reads this phone's screen activity and Health Connect sleep sessions to " +
            "work out when you slept. Only the inferred windows leave the phone — " +
            "never a raw activity stream. Kept on the phone for 14 days."

    /** Collection requires pairing and explicit consent; nothing else is enough. */
    fun canCapture(paired: Boolean, consent: Boolean): Boolean = paired && consent

    /** Only offer the Health Connect permission action while consent is on. */
    fun canRequestSleepPermission(
        consent: Boolean,
        healthConnectAvailable: Boolean,
        sleepPermission: Boolean,
    ): Boolean = consent && healthConnectAvailable && !sleepPermission

    /** Only offer the Usage Access action while consent is on and access is missing. */
    fun canRequestUsageAccess(consent: Boolean, usageAccess: Boolean): Boolean =
        consent && !usageAccess

    /** Turning consent off deletes the retained evidence (privacy-first withdrawal). */
    fun deletesOnToggle(enabledBefore: Boolean, enabledAfter: Boolean): Boolean =
        enabledBefore && !enabledAfter

    /** The most recent derived window, or null when no night has evidence. */
    fun lastNight(snapshot: SleepEvidence.EvidenceSnapshot): SleepEvidence.SleepWindow? =
        snapshot.sleepWindows.maxByOrNull { it.startMs }

    fun lastNightLabel(window: SleepEvidence.SleepWindow?, zone: ZoneId): String {
        if (window == null) return "No nights yet"
        val start = CLOCK.format(Instant.ofEpochMilli(window.startMs).atZone(zone))
        val end = CLOCK.format(Instant.ofEpochMilli(window.endMs).atZone(zone))
        val source = when (window.source) {
            SleepEvidence.SleepSource.HEALTH_CONNECT -> "Health Connect"
            SleepEvidence.SleepSource.PHONE_ACTIVITY -> "Phone activity"
        }
        return "$start → $end · ${window.confidence.wire} · $source"
    }

    fun nightsLabel(count: Int): String =
        if (count <= 0) "No nights yet" else "$count ${if (count == 1) "night" else "nights"} retained"
}
