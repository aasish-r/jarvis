package com.jarvis.wellbeing

/**
 * Android-free Health Connect status rules for the More screen. The live reads
 * live in [HealthConnectApi]; this object only turns injected flags into copy,
 * so the Connection/Health Connect cards stay unit-testable.
 */
object HealthConnectStatus {
    /** The data types shown under Health Connect, in mockup order. */
    fun dataTypes(): List<String> = HealthConnectSync.categories()

    /**
     * Whether one data type is included. Sleep is optional (#175): it can be
     * denied while the core record types stay included.
     */
    fun dataTypeStatus(label: String, healthGranted: Boolean, sleepGranted: Boolean): String =
        when {
            label == "sleep" -> if (sleepGranted) "Included" else "—"
            healthGranted -> "Included"
            else -> "—"
        }

    /** The state line shown next to "Sync" in the Health Connect card. */
    fun syncSummary(
        paired: Boolean,
        available: Boolean,
        disconnected: Boolean,
        granted: Boolean,
        cursor: String?,
    ): String {
        if (!paired) return "Pair Jarvis first"
        if (!available) return "Unavailable on this device"
        if (disconnected) return "Disconnected"
        if (!granted) return "Permissions needed"
        val synced = !cursor.isNullOrEmpty()
        return if (synced) "Synced" else "Not synced yet"
    }

    /** "Sync now" runs only when paired, available, connected and granted. */
    fun canSync(
        paired: Boolean,
        available: Boolean,
        disconnected: Boolean,
        granted: Boolean,
    ): Boolean = paired && available && !disconnected && granted

    /** Connect/reconnect shows when there is something to (re)establish. */
    fun canConnect(
        paired: Boolean,
        available: Boolean,
        disconnected: Boolean,
        granted: Boolean,
    ): Boolean = paired && available && (disconnected || !granted)

    /** Disconnect shows only while an active connection exists. */
    fun canDisconnect(
        paired: Boolean,
        available: Boolean,
        disconnected: Boolean,
        granted: Boolean,
    ): Boolean = paired && available && !disconnected && granted

    /**
     * The background-access action shows when the device supports it, the user
     * is connected, and the separate background read permission is missing.
     */
    fun canRequestBackground(
        paired: Boolean,
        available: Boolean,
        backgroundFeature: Boolean,
        disconnected: Boolean,
        granted: Boolean,
        backgroundGranted: Boolean,
    ): Boolean = paired && available && backgroundFeature && !disconnected && granted &&
        !backgroundGranted
}
