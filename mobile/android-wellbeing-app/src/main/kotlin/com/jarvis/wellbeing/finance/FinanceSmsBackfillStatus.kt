package com.jarvis.wellbeing.finance

/**
 * Quiet copy and gating for the one-time SMS import in More → Money capture
 * (#339). Android-free so the UI state rules are unit-testable.
 */
object FinanceSmsBackfillStatus {
    const val EXPLAINER =
        "Import existing bank SMS once. Only allowlisted senders leave the phone; " +
            "clear spends book automatically, the uncertain ones wait in the review strip."

    const val CONTINUE_HINT =
        "Run it again to continue with older messages — the last import remembers where it stopped."

    const val CONFIRMATION =
        "Jarvis reads your SMS inbox on this phone and uploads only allowlisted bank " +
            "messages from the last year. This is a one-time import: clear spends are " +
            "booked with the same confidence rules as live capture, and only the ones " +
            "Jarvis is unsure about wait for review."

    const val NOT_RECOVERABLE =
        "Notifications posted before capture started can't be recovered — this imports " +
            "bank SMS only."

    const val DISABLED_NOT_IN_BUILD = "Past bank messages can't be imported in this build."
    const val DISABLED_NOT_PAIRED = "Pair the device first."
    const val DISABLED_SMS_OFF = "Turn on Bank SMS capture first."
    const val DISABLED_NO_PERMISSION = "Allow SMS access first."

    /** Null means import is available; otherwise the one-line reason it is not. */
    fun disabledHint(
        buildEnabled: Boolean,
        paired: Boolean,
        optedIn: Boolean,
        permissionGranted: Boolean,
    ): String? = when {
        !buildEnabled -> DISABLED_NOT_IN_BUILD
        !paired -> DISABLED_NOT_PAIRED
        !optedIn -> DISABLED_SMS_OFF
        !permissionGranted -> DISABLED_NO_PERMISSION
        else -> null
    }

    fun canImport(
        buildEnabled: Boolean,
        paired: Boolean,
        optedIn: Boolean,
        permissionGranted: Boolean,
        running: Boolean,
    ): Boolean = !running && disabledHint(buildEnabled, paired, optedIn, permissionGranted) == null

    fun progressLabel(progress: SmsBackfillProgress): String = when {
        progress.scanned == 0 -> "Reading messages…"
        progress.imported == 0 -> "Scanned ${progress.scanned} message(s)…"
        else -> "Scanned ${progress.scanned} · ${progress.imported} bank message(s) found"
    }

    fun summaryLabel(summary: SmsBackfillSummary): String {
        summary.error?.let { return it }
        if (summary.cancelled) return "Import stopped."
        val complete = summary.historyComplete
        return when {
            summary.scanned == 0 && complete ->
                "Nothing older to import — you're through the last year."
            summary.scanned == 0 -> "No messages in the last year to scan."
            summary.matched == 0 && complete ->
                "No more bank transaction messages in the last year."
            summary.matched == 0 ->
                "No bank messages in that older stretch — run again to continue."
            summary.imported == 0 && summary.alreadyQueued > 0 && complete ->
                "Already imported — that's the end of your last year."
            summary.imported == 0 && summary.alreadyQueued > 0 ->
                "Already imported — run again to continue older."
            summary.imported == 0 ->
                if (complete) {
                    "Nothing new to import — that's the end of your last year."
                } else {
                    "Nothing new to import — run again to continue older."
                }
            else -> buildString {
                append(
                    if (summary.imported == 1) {
                        "Imported 1 bank message"
                    } else {
                        "Imported ${summary.imported} bank messages"
                    },
                )
                if (summary.duplicates > 0) {
                    append(" · ${summary.duplicates} already imported")
                }
                if (summary.failures > 0) {
                    append(" · some uploads will retry")
                }
                append(
                    if (complete) {
                        " · that's all your bank SMS from the last year"
                    } else {
                        " · run again to continue older"
                    },
                )
            }
        }
    }

    fun lastImportLabel(lastImportAtMs: Long?, nowMs: Long): String? {
        if (lastImportAtMs == null) return null
        val minutes = ((nowMs - lastImportAtMs) / 60_000L).coerceAtLeast(0)
        val whenText = when {
            minutes < 1 -> "just now"
            minutes < 60 -> "$minutes min ago"
            minutes < 1_440 -> "${minutes / 60} h ago"
            else -> "${minutes / 1_440} d ago"
        }
        return "Last import: $whenText"
    }
}
