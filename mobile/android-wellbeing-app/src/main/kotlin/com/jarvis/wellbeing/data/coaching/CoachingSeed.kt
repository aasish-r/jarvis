package com.jarvis.wellbeing.data.coaching

/**
 * A request to open one check-back in Chat. The shell builds it from the bell
 * row (or a notification extra), so Chat knows the check-back metadata without
 * inventing any of it.
 */
data class CoachingSeedRequest(
    val suggestionId: String,
    val checkBack: CoachingCheckBack?,
    /** The bell row's wire type when known; a Money type is opened, not seeded. */
    val type: String? = null,
) {
    /** Money items open through the suggestion open route (#536). */
    val opensSuggestion: Boolean get() = com.jarvis.wellbeing.data.finance.isFinanceOpenType(type)
}

/** The lifecycle of the native resolve card under the seeded message. */
enum class DispositionPhase { Idle, Saving, Saved, Failed }

/**
 * The resolve card rendered under the seeded assistant message (#190/#191).
 *
 * It is native app UI, not a View Component (ADR-0030), and it carries the same
 * honour rules as the bell: only `Done` is one tap, and only when the server's
 * `one_tap_done` says the linked task makes it so. `Dropped` may record no
 * reason (ADR-0035). The card is never marked saved before the server ACK, and
 * the resolved line is rendered from the item the server returns.
 */
data class SeedDispositionCard(
    val checkBack: CoachingCheckBack?,
    val title: String,
    val timingLine: String?,
    val outcomes: List<DispositionOutcome>,
    val phase: DispositionPhase = DispositionPhase.Idle,
    val resolvedOutcome: DispositionOutcome? = null,
    val reason: DispositionReason? = null,
    val nextStep: String? = null,
    val error: String? = null,
) {
    val taskId: String? get() = checkBack?.taskId

    /** `Done`, or `Dropped — Things changed`. */
    val resolvedLabel: String?
        get() {
            val outcome = resolvedOutcome ?: return null
            val reasonLabel = reason?.label
            return if (reasonLabel == null) outcome.label else "${outcome.label} — $reasonLabel"
        }

    fun saving(outcome: DispositionOutcome, reason: DispositionReason?): SeedDispositionCard =
        copy(
            phase = DispositionPhase.Saving,
            resolvedOutcome = outcome,
            reason = reason,
            error = null,
            nextStep = null,
        )

    /**
     * The server ACKed. The returned item is the record: its [status] names the
     * outcome and its [reason] the explanation, so the resolved line never reads
     * a local guess. The local outcome/reason are only the fallback for a
     * malformed reply.
     */
    fun saved(item: CoachingDayItem?, nextStep: String): SeedDispositionCard = copy(
        phase = DispositionPhase.Saved,
        resolvedOutcome = item?.resolvedOutcome() ?: resolvedOutcome,
        reason = item?.reason ?: reason,
        nextStep = nextStep,
        error = null,
    )

    fun failed(message: String): SeedDispositionCard = copy(
        phase = DispositionPhase.Failed,
        resolvedOutcome = null,
        reason = null,
        nextStep = null,
        error = message,
    )
}

/** The item's own status folded onto the phone's two outcomes. */
private fun CoachingDayItem.resolvedOutcome(): DispositionOutcome? = when (status) {
    "done" -> DispositionOutcome.Done
    "cancelled", "canceled", "dropped" -> DispositionOutcome.Dropped
    else -> null
}

/** The card for a seeded check-back, or null when the row carried no metadata. */
fun seedCardFor(
    checkBack: CoachingCheckBack?,
    bodyText: String,
    today: java.time.LocalDate,
): SeedDispositionCard? {
    if (checkBack == null) return null
    return SeedDispositionCard(
        checkBack = checkBack,
        title = checkBack.what.ifBlank { bodyText },
        timingLine = checkBack.timingLine(today),
        outcomes = checkBack.outcomes,
    )
}
