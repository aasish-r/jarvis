package com.jarvis.wellbeing.finance

/**
 * Quiet copy and gating for the More screen's Money capture card (#331).
 * Android-free so the rules are unit-testable with a fixed clock.
 */
object FinanceCaptureStatus {
    const val STATUS_GRANTED = "On"
    const val STATUS_MISSING = "Off"
    const val STATUS_NOT_PAIRED = "Pair the device first"

    fun notificationAccessLabel(granted: Boolean): String =
        if (granted) STATUS_GRANTED else STATUS_MISSING

    fun smsOptInLabel(buildEnabled: Boolean, optedIn: Boolean, permissionGranted: Boolean): String =
        when {
            !buildEnabled -> "Not in this build"
            !optedIn -> STATUS_MISSING
            !permissionGranted -> "Allow SMS access"
            else -> STATUS_GRANTED
        }

    fun lastUploadLabel(lastUploadAtMs: Long?, uploaded: Int, error: String?, nowMs: Long): String {
        if (error != null) return error
        if (lastUploadAtMs == null) return "Not uploaded yet"
        val minutes = ((nowMs - lastUploadAtMs) / 60_000L).coerceAtLeast(0)
        val whenText = when {
            minutes < 1 -> "Just now"
            minutes < 60 -> "$minutes min ago"
            minutes < 1_440 -> "${minutes / 60} h ago"
            else -> "${minutes / 1_440} d ago"
        }
        return if (uploaded > 0) "$whenText · $uploaded item${if (uploaded == 1) "" else "s"}" else whenText
    }

    fun pendingLabel(pending: Int): String =
        if (pending == 0) "None waiting" else "$pending waiting"

    fun canUpload(paired: Boolean, pending: Int): Boolean = paired && pending > 0

    fun allowlistSummary(): String =
        FinanceCaptureConfig.ALLOWED_APPS.joinToString(", ") { it.label }

    fun summaryCopy(): String =
        "Only payment alerts from the apps below are read on this phone. Jarvis never " +
            "gets the rest of your notifications, and captures without a clear account " +
            "show up in the Money review strip instead of being booked."
}
