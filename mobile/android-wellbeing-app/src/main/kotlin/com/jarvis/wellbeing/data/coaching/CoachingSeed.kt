package com.jarvis.wellbeing.data.coaching

/**
 * A request to open one check-back in Chat. The shell builds it from the bell
 * row (or a notification extra), so Chat knows the promise metadata without
 * inventing any of it.
 */
data class CoachingSeedRequest(
    val suggestionId: String,
    val checkBack: CoachingCheckBack?,
)

/** The lifecycle of the native disposition card under the seeded message. */
enum class DispositionPhase { Idle, Saving, Saved, Failed }

/**
 * The disposition card rendered under the seeded assistant message (#190/#191).
 *
 * It is native app UI, not a View Component (ADR-0030), and it carries the same
 * honour rules as the bell: only `Kept` is one tap, and only when the server's
 * `one_tap_done` says the promise's ref makes it so. The card is never marked
 * kept before the server ACK.
 */
data class SeedDispositionCard(
    val checkBack: CoachingCheckBack?,
    val title: String,
    val timingLine: String?,
    val outcomes: List<DispositionOutcome>,
    val phase: DispositionPhase = DispositionPhase.Idle,
    val resolvedOutcome: DispositionOutcome? = null,
    val reason: CommitmentReason? = null,
    val nextStep: String? = null,
    val error: String? = null,
) {
    val commitmentId: String? get() = checkBack?.commitmentId

    /** `Kept`, or `Moved — I forgot`, or `Dropped — Things changed`. */
    val resolvedLabel: String?
        get() {
            val outcome = resolvedOutcome ?: return null
            val reasonLabel = reason?.label
            return if (reasonLabel == null) outcome.label else "${outcome.label} — $reasonLabel"
        }

    fun saving(outcome: DispositionOutcome, reason: CommitmentReason?): SeedDispositionCard =
        copy(
            phase = DispositionPhase.Saving,
            resolvedOutcome = outcome,
            reason = reason,
            error = null,
            nextStep = null,
        )

    fun saved(nextStep: String): SeedDispositionCard = copy(
        phase = DispositionPhase.Saved,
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
