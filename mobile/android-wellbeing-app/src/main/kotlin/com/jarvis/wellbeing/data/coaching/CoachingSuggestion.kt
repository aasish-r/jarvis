package com.jarvis.wellbeing.data.coaching

import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

/** The three coaching bell types (#179). The wire strings stay the source of truth. */
const val COACHING_CHECK_BACK = "coaching_check_back"
const val COACHING_CANDIDATE = "coaching_candidate"
const val COACHING_OFFER = "coaching_offer"

val COACHING_TYPES: Set<String> = setOf(COACHING_CHECK_BACK, COACHING_CANDIDATE, COACHING_OFFER)

/** Bell order (lowest first), matching the server's `bell_rank`. */
const val CHECK_BACK_RANK = 0
const val CANDIDATE_RANK = 1
const val OFFER_RANK = 2
const val DEFAULT_RANK = 3

fun isCoachingType(type: String?): Boolean = type in COACHING_TYPES

fun coachingRank(type: String?): Int = when (type) {
    COACHING_CHECK_BACK -> CHECK_BACK_RANK
    COACHING_CANDIDATE -> CANDIDATE_RANK
    COACHING_OFFER -> OFFER_RANK
    else -> DEFAULT_RANK
}

/**
 * The card's eyebrow. Non-coaching suggestions keep their raw wire type, exactly
 * as the web bell does.
 */
fun coachingTypeLabel(type: String): String = when (type) {
    COACHING_CHECK_BACK -> "Check-back"
    COACHING_CANDIDATE -> "Candidate"
    COACHING_OFFER -> "Plan offer"
    else -> type
}

/** The provenance line, or null when there is nothing honest to say. */
fun coachingProvenance(type: String, inputSourceId: String?): String? = when (type) {
    COACHING_CHECK_BACK -> "from a promise"
    else -> inputSourceId?.takeIf { it.isNotBlank() }?.let { "from journal" }
}

/**
 * Canonical bell order: check-back > candidate > offer > everything else, then
 * newest within a rank. Mirrors `suggestions.coaching.sort_bell_order` so the
 * phone and the web agree without a second ordering rule.
 */
fun bellOrder(suggestions: List<PendingSuggestion>): List<PendingSuggestion> {
    val newestFirst = suggestions.sortedByDescending { createdAtMillis(it) }
    return newestFirst.sortedBy { coachingRank(it.type) }
}

/**
 * The bell's visible agenda: ordered, with coaching items past `expires_at`
 * hidden. Expiry is still enforced server-side; this only keeps a cached
 * snapshot honest until the next read replaces it.
 */
fun bellAgenda(
    suggestions: List<PendingSuggestion>,
    today: LocalDate,
): List<PendingSuggestion> = bellOrder(suggestions).filterNot { suggestion ->
    coachingExpiry(suggestion)?.let { today > it } == true
}

private fun createdAtMillis(suggestion: PendingSuggestion): Long =
    runCatching {
        java.time.OffsetDateTime.parse(suggestion.createdAt).toInstant().toEpochMilli()
    }.getOrDefault(0L)

/** A parsed `coaching_check_back` suggestion; null when the row is not one. */
data class CoachingCheckBack(
    val suggestionId: String,
    val commitmentId: String,
    val what: String,
    val dueAt: LocalDate?,
    val checkBackAt: LocalDate?,
    val expiresAt: LocalDate?,
    val signalKind: String?,
    val allowedOutcomes: List<DispositionOutcome>,
    val oneTapDone: Boolean,
    val delivery: String?,
) {
    /**
     * The outcomes the phone may offer. `Kept` is one tap only when the server
     * says the commitment's ref makes it honestly one tap; otherwise keeping it
     * belongs to the conversation and only moved/dropped are offered.
     */
    val outcomes: List<DispositionOutcome>
        get() = allowedOutcomes.filter { it != DispositionOutcome.Done || oneTapDone }

    val canOneTapKept: Boolean get() = oneTapDone && DispositionOutcome.Done in allowedOutcomes

    fun isExpiredAt(today: LocalDate): Boolean = expiresAt?.let { today > it } == true

    /**
     * The promise's due/check-back line. Never a score, streak or count: only the
     * two dates the server sent, in the device's zone.
     */
    fun timingLine(today: LocalDate): String? {
        val parts = buildList {
            dueAt?.let { add("Due ${dayLabel(it, today)}") }
            checkBackAt?.let { add("check back ${dayLabel(it, today)}") }
        }
        return parts.takeIf { it.isNotEmpty() }?.joinToString(" · ")
    }

    companion object {
        fun from(suggestion: PendingSuggestion): CoachingCheckBack? {
            if (suggestion.type != COACHING_CHECK_BACK) return null
            val data = suggestion.parsedData
            val commitmentId = data.string("commitment_id") ?: return null
            val allowed = data.outcomes("allowed_outcomes")
            return CoachingCheckBack(
                suggestionId = suggestion.id,
                commitmentId = commitmentId,
                what = data.string("what").orEmpty(),
                dueAt = data.date("due_at"),
                checkBackAt = data.date("check_back_at"),
                expiresAt = data.date("expires_at"),
                signalKind = data.string("signal_kind"),
                // The domain constant is the full set; an absent field is not a
                // reason to hide an outcome the server will accept.
                allowedOutcomes = allowed.ifEmpty {
                    listOf(
                        DispositionOutcome.Done,
                        DispositionOutcome.Moved,
                        DispositionOutcome.Dropped,
                    )
                },
                oneTapDone = data["one_tap_done"] as? Boolean ?: false,
                delivery = data.string("delivery"),
            )
        }
    }
}

/** A parsed `coaching_candidate` suggestion (an ambiguous journal intention). */
data class CoachingCandidate(
    val suggestionId: String,
    val quote: String,
    val what: String,
    val sourceDate: LocalDate?,
    val expiresAt: LocalDate?,
) {
    companion object {
        fun from(suggestion: PendingSuggestion): CoachingCandidate? {
            if (suggestion.type != COACHING_CANDIDATE) return null
            val data = suggestion.parsedData
            return CoachingCandidate(
                suggestionId = suggestion.id,
                quote = data.string("quote").orEmpty(),
                what = data.string("what").orEmpty(),
                sourceDate = data.date("source_date"),
                expiresAt = data.date("expires_at"),
            )
        }
    }
}

/** A parsed `coaching_offer` suggestion (a signal-driven plan change). */
data class CoachingOffer(
    val suggestionId: String,
    val signalKind: String?,
    val what: String,
    val proposal: String?,
    val refType: String?,
    val refId: String?,
    val expiresAt: LocalDate?,
) {
    companion object {
        fun from(suggestion: PendingSuggestion): CoachingOffer? {
            if (suggestion.type != COACHING_OFFER) return null
            val data = suggestion.parsedData
            return CoachingOffer(
                suggestionId = suggestion.id,
                signalKind = data.string("signal_kind"),
                what = data.string("what").orEmpty(),
                proposal = data.string("proposal"),
                refType = data.string("ref_type"),
                refId = data.string("ref_id"),
                expiresAt = data.date("expires_at"),
            )
        }
    }
}

/** The coaching view of one bell row, without a parallel suggestion model. */
sealed interface CoachingItem {
    val suggestion: PendingSuggestion
    val expiresAt: LocalDate?

    data class CheckBack(
        override val suggestion: PendingSuggestion,
        val checkBack: CoachingCheckBack,
    ) : CoachingItem {
        override val expiresAt: LocalDate? get() = checkBack.expiresAt
    }

    data class Candidate(
        override val suggestion: PendingSuggestion,
        val candidate: CoachingCandidate,
    ) : CoachingItem {
        override val expiresAt: LocalDate? get() = candidate.expiresAt
    }

    data class Offer(
        override val suggestion: PendingSuggestion,
        val offer: CoachingOffer,
    ) : CoachingItem {
        override val expiresAt: LocalDate? get() = offer.expiresAt
    }

    companion object {
        /** The typed item for [suggestion], or null for a non-coaching row. */
        fun of(suggestion: PendingSuggestion): CoachingItem? = when (suggestion.type) {
            COACHING_CHECK_BACK -> CoachingCheckBack.from(suggestion)
                ?.let { CheckBack(suggestion, it) }

            COACHING_CANDIDATE -> CoachingCandidate.from(suggestion)
                ?.let { Candidate(suggestion, it) }

            COACHING_OFFER -> CoachingOffer.from(suggestion)
                ?.let { Offer(suggestion, it) }

            else -> null
        }
    }
}

/**
 * What a coaching card can do, derived once so the bell, the seeded card and the
 * Today items cannot drift. [keptOneTap] is the honour rule: only `Kept` is one
 * tap, and only when the server says the promise's ref makes it one.
 */
data class CoachingCardState(
    val suggestionId: String,
    val kind: String,
    val typeLabel: String,
    val bodyText: String,
    val contextLine: String?,
    val outcomes: List<DispositionOutcome>,
    val keptOneTap: Boolean,
    val opensConversation: Boolean,
    val canNotNow: Boolean,
) {
    companion object {
        fun of(suggestion: PendingSuggestion, today: LocalDate): CoachingCardState? {
            when (val item = CoachingItem.of(suggestion)) {
                is CoachingItem.CheckBack -> {
                    val checkBack = item.checkBack
                    return CoachingCardState(
                        suggestionId = suggestion.id,
                        kind = suggestion.type,
                        typeLabel = coachingTypeLabel(suggestion.type),
                        bodyText = suggestion.bodyText,
                        contextLine = checkBack.timingLine(today),
                        outcomes = checkBack.outcomes,
                        keptOneTap = checkBack.canOneTapKept,
                        opensConversation = true,
                        canNotNow = true,
                    )
                }

                is CoachingItem.Candidate -> return CoachingCardState(
                    suggestionId = suggestion.id,
                    kind = suggestion.type,
                    typeLabel = coachingTypeLabel(suggestion.type),
                    bodyText = suggestion.bodyText,
                    contextLine = null,
                    outcomes = emptyList(),
                    keptOneTap = false,
                    opensConversation = false,
                    canNotNow = true,
                )

                is CoachingItem.Offer -> return CoachingCardState(
                    suggestionId = suggestion.id,
                    kind = suggestion.type,
                    typeLabel = coachingTypeLabel(suggestion.type),
                    bodyText = suggestion.bodyText,
                    contextLine = null,
                    outcomes = emptyList(),
                    keptOneTap = false,
                    opensConversation = false,
                    canNotNow = true,
                )

                null -> return null
            }
        }
    }
}

// --- parsed_data helpers ----------------------------------------------------

private fun coachingExpiry(suggestion: PendingSuggestion): LocalDate? = when (suggestion.type) {
    COACHING_CHECK_BACK -> CoachingCheckBack.from(suggestion)?.expiresAt
    COACHING_CANDIDATE -> CoachingCandidate.from(suggestion)?.expiresAt
    COACHING_OFFER -> CoachingOffer.from(suggestion)?.expiresAt
    else -> null
}

internal fun Map<String, Any?>.string(key: String): String? =
    (this[key] as? String)?.takeIf { it.isNotBlank() }

/**
 * Parse a server date field, tolerantly. `parsed_data` carries plain dates for
 * commitment fields, but a datetime is accepted and truncated: every coaching
 * boundary is a user-local day (Ruling 12).
 */
internal fun Map<String, Any?>.date(key: String): LocalDate? {
    val raw = when (val value = this[key]) {
        is String -> value
        is LocalDate -> return value
        null -> return null
        else -> value.toString()
    }
    return parseLocalDate(raw)
}

internal fun parseLocalDate(raw: String?): LocalDate? {
    val value = raw?.trim().orEmpty()
    if (value.length < 10) return null
    return runCatching { LocalDate.parse(value.take(10)) }.getOrNull()
}

internal fun Map<String, Any?>.outcomes(key: String): List<DispositionOutcome> {
    val raw = this[key] ?: return emptyList()
    val values = when (raw) {
        is Collection<*> -> raw.filterIsInstance<String>()
        is Array<*> -> raw.filterIsInstance<String>()
        else -> return emptyList()
    }
    // `allowed_outcomes` speaks the commitment vocabulary (`kept`), while the
    // disposition body speaks `done`; they are the same terminal outcome.
    return values.mapNotNull { allowedOutcome(it) }.distinct()
}

private fun allowedOutcome(value: String): DispositionOutcome? = when (value) {
    "kept" -> DispositionOutcome.Done
    else -> DispositionOutcome.fromWire(value)
}

private val DAY_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("MMM d", Locale.getDefault())

/** "today", "tomorrow", "yesterday", or "Oct 3" in the device's locale. */
internal fun dayLabel(day: LocalDate, today: LocalDate): String = when (day) {
    today -> "today"
    today.plusDays(1) -> "tomorrow"
    today.minusDays(1) -> "yesterday"
    else -> day.format(DAY_FORMAT)
}
