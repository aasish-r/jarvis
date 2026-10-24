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
 *
 * A reason is a suggestion, never a requirement (ADR-0035): both outcomes are
 * allowed to record without one, and the chips stay optional.
 */
enum class DispositionReason(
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
        val all: List<DispositionReason> = entries.toList()

        /** Parse a wire value; an unknown or missing reason is null, never a default. */
        fun fromWire(value: String?): DispositionReason? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/**
 * The two terminal outcomes a resolve may write (`done | dropped`).
 *
 * Neither requires a reason: a tick is a complete answer on its own, and a drop
 * records the gesture even when the user does not want to explain it. `moved`
 * is not an outcome — rescheduling is a plan edit and records nothing
 * (ADR-0035).
 */
enum class DispositionOutcome(val wire: String, val label: String) {
    Done("done", "Done"),
    Dropped("dropped", "Dropped"),
    ;

    companion object {
        fun fromWire(value: String?): DispositionOutcome? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/**
 * The types a resolve can be written against. `time_block` is the server's name
 * for a planner slot; the phone never renames it.
 */
enum class DispositionRefType(val wire: String) {
    TimeBlock("time_block"),
    Task("task"),
    ;

    companion object {
        fun fromWire(value: String?): DispositionRefType? =
            value?.let { wire -> entries.firstOrNull { it.wire == wire } }
    }
}

/**
 * One resolve write: `POST /api/coaching/resolve`. The request carries the
 * outcome and an optional reason for the item itself; there is no separate
 * disposition record, no client idempotency key and no note (ADR-0035).
 */
data class ResolveRequest(
    val refType: DispositionRefType,
    val refId: String,
    val outcome: DispositionOutcome,
    val reason: DispositionReason? = null,
)

/**
 * `POST /api/coaching/resolve`'s reply: the item as it now reads, the one-line
 * next step the reason selects, and the refreshed day line (null when unknown).
 */
data class ResolveResult(
    val item: CoachingDayItem?,
    val nextStep: String,
    val dayLine: String?,
)
