package com.jarvis.wellbeing.data.coaching

/**
 * The closed eight-reason taxonomy (design record §5.11), in the record's order,
 * mirrored from `backend/app/domains/coaching/reasons.py` and the web's
 * `coachingReasons.ts`.
 *
 * The label is what the reason *sounds like* to the user, never the enum name.
 * The meaning and the intervention are shown only after a reason is chosen, so
 * the picker never reads as a judgement. The order is the picker order: "I
 * forgot" is the most common reason and the most fixable, so it stays first.
 */
enum class CommitmentReason(
    val wire: String,
    val label: String,
    val meaning: String,
    val nextStep: String,
) {
    NoCue(
        wire = "no-cue",
        label = "I forgot",
        meaning = "The prompt was missing; you knew what to do.",
        nextStep = "Add or move the anchor so it happens without remembering.",
    ),
    Capacity(
        wire = "capacity",
        label = "Life got in the way",
        meaning = "You could do it, but not this week.",
        nextStep = "Shrink this week, or take a capacity week.",
    ),
    TooHard(
        wire = "too-hard",
        label = "The step was too big",
        meaning = "The plan asked for more than the day allowed.",
        nextStep = "Make the step permanently smaller.",
    ),
    Unclear(
        wire = "unclear",
        label = "I didn't know where to start",
        meaning = "The next action was never concrete enough to begin.",
        nextStep = "Name the first two minutes.",
    ),
    Avoidance(
        wire = "avoidance",
        label = "I didn't want to",
        meaning = "You could have, but it felt heavy.",
        nextStep = "Talk through what made it heavy. Dropping stays allowed.",
    ),
    NoLongerMatters(
        wire = "no-longer-matters",
        label = "It doesn't matter any more",
        meaning = "The goal itself changed.",
        nextStep = "Drop it and name what replaces it.",
    ),
    ContextChanged(
        wire = "context-changed",
        label = "Things changed",
        meaning = "Your days moved under the plan.",
        nextStep = "Rebuild the anchor for how life looks now.",
    ),
    Replaced(
        wire = "replaced",
        label = "I did something else instead",
        meaning = "Something else already took its place.",
        nextStep = "Record the replacement; nothing to negotiate.",
    ),
    ;

    companion object {
        /** The picker order; never sorted, never re-ordered by the UI. */
        val all: List<CommitmentReason> = entries.toList()

        /** Parse a wire value; an unknown or missing reason is null, never a default. */
        fun fromWire(value: String?): CommitmentReason? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/**
 * The three terminal outcomes a disposition may write (`done | moved | dropped`).
 *
 * `Done` is the wire spelling of the user-facing "Kept": `kept` is the only
 * reason-free outcome, which is what makes it one tap where a tap is honest.
 */
enum class DispositionOutcome(val wire: String, val label: String) {
    Done("done", "Kept"),
    Moved("moved", "Moved"),
    Dropped("dropped", "Dropped"),
    ;

    /** A non-kept outcome must carry a reason; the reason sheet enforces it. */
    val requiresReason: Boolean get() = this != Done

    companion object {
        fun fromWire(value: String?): DispositionOutcome? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/**
 * The types a disposition can be written against. `time_block` is the server's
 * name for a planner slot; the phone never renames it.
 */
enum class DispositionRefType(val wire: String) {
    TimeBlock("time_block"),
    Task("task"),
    Commitment("commitment"),
    ;

    companion object {
        fun fromWire(value: String?): DispositionRefType? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/** One disposition write; [clientActionId] makes a retry safe (server dedupe). */
data class DispositionRequest(
    val refType: DispositionRefType,
    val refId: String,
    val outcome: DispositionOutcome,
    val reason: CommitmentReason? = null,
    val note: String? = null,
    val clientActionId: String,
) {
    /**
     * The idempotency key format the web uses, so a retry from either client
     * lands on the same server row.
     */
    companion object {
        fun forItem(
            refType: DispositionRefType,
            refId: String,
            outcome: DispositionOutcome,
            reason: CommitmentReason? = null,
            note: String? = null,
        ): DispositionRequest = DispositionRequest(
            refType = refType,
            refId = refId,
            outcome = outcome,
            reason = reason,
            note = note,
            clientActionId = "${refType.wire}:$refId:${outcome.wire}",
        )
    }
}

/** One item a disposition was written against, as the server returns it. */
data class DispositionItem(
    val refType: DispositionRefType?,
    val refId: String,
    val status: String,
    val reason: CommitmentReason?,
    val title: String,
    val minutes: Int?,
)

/**
 * `POST /api/coaching/dispositions`' reply: the updated item, the one-line next
 * step the reason selects, and the refreshed day line (null when unknown).
 */
data class DispositionResult(
    val item: DispositionItem?,
    val nextStep: String,
    val dayLine: String?,
)
