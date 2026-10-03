package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.TodaySchedule
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

/**
 * Pure display rules for the transcript (mockup A1/B1/B3).
 *
 * Everything here is Android-free so the opening-witness copy, the day-divider
 * boundaries, and the action-chip labels can be unit-tested on the JVM. The
 * screen only positions what these functions return.
 */
object TranscriptFormat {

    private val DAY_LABEL_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("h:mm a")
    private val SHORT_DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("MMM d")

    /**
     * The opening witness narration block (mockup A1): date eyebrow, greeting,
     * narration, and affirmation. Sourced from today's planner slots where
     * available, and quiet when there is nothing to witness (mockup B1).
     */
    data class OpeningWitness(
        val eyebrow: String,
        val greeting: String,
        val narration: String?,
        val affirmation: String?,
    )

    /**
     * Build the opening block from the day's slots and [now]. The narration is
     * present only when there is a day to witness; the empty state (B1) keeps
     * just the eyebrow and greeting.
     */
    fun openingWitness(
        day: TodaySchedule.Today,
        now: OffsetDateTime,
        displayName: String? = null,
    ): OpeningWitness = OpeningWitness(
        eyebrow = TodaySchedule.dateEyebrow(now),
        greeting = greetingFor(now, displayName),
        narration = narrationFor(day),
        affirmation = affirmationFor(day),
    )

    /** "Good morning/afternoon/evening, Aasish." — the name is optional. */
    fun greetingFor(now: OffsetDateTime, displayName: String? = null): String {
        val part = when (now.hour) {
            in 0..11 -> "morning"
            in 12..16 -> "afternoon"
            else -> "evening"
        }
        val name = displayName?.trim()?.takeIf { it.isNotEmpty() }
        return if (name == null) {
            "Good $part."
        } else {
            "Good $part, $name."
        }
    }

    /**
     * One to two witness-true sentences about the day, in effort language. A
     * day with nothing planned yields null so the screen shows "Ask me
     * anything." instead of an empty narration (mockup B1).
     */
    fun narrationFor(day: TodaySchedule.Today): String? {
        if (day.isEmpty) return null
        val parts = mutableListOf<String>()

        val focusAndMeetings = day.upcoming.size + (if (day.now != null) 1 else 0)
        when {
            focusAndMeetings == 1 -> parts += "One block is on your calendar."
            focusAndMeetings > 1 -> parts += "$focusAndMeetings blocks are on your calendar."
        }
        if (day.tasks.isNotEmpty()) {
            parts += if (day.tasks.size == 1) {
                "One task is due."
            } else {
                "${day.tasks.size} tasks are due."
            }
        }
        day.now?.let { parts += "Right now: ${it.title}." }
        return parts.joinToString(" ").takeIf { it.isNotEmpty() }
    }

    /**
     * A single unconditional sentence, mirroring the web Today page's
     * affirmation. Only shown when the day has something in it.
     */
    fun affirmationFor(day: TodaySchedule.Today): String? = when {
        day.isEmpty -> null
        day.now != null -> "That's a good amount of day."
        day.tasks.isNotEmpty() -> "You're carrying what matters."
        else -> "That's a good amount of day."
    }

    /**
     * The day divider label between turns (mockup A1: "Today · 6:42 pm").
     * [date] and [now] are compared on their local calendar day: today's turns
     * read "Today · h:mm am/pm"; anything else reads "Mon d · h:mm am/pm".
     */
    fun dayDividerLabel(at: OffsetDateTime, now: OffsetDateTime): String {
        val time = at.format(DAY_LABEL_TIME).lowercase(Locale.getDefault())
        val day = if (at.toLocalDate() == now.toLocalDate()) {
            "Today"
        } else {
            at.toLocalDate().format(SHORT_DAY)
        }
        return "$day · $time"
    }

    /**
     * True when a divider is needed above the turn starting at [createdAt]:
     * the first turn, or a turn on a different calendar day than [previousAt].
     */
    fun needsDayDivider(createdAt: OffsetDateTime, previousAt: OffsetDateTime?): Boolean =
        previousAt == null || createdAt.toLocalDate() != previousAt.toLocalDate()

    /** The label for an undoable action's chip: "Undo logged water". */
    fun undoLabel(action: ConversationAction): String =
        "Undo ${action.label.lowercase(Locale.getDefault())}"

    /** The quiet non-undoable status: "Task added applied" / "Water undone". */
    fun appliedLabel(action: ConversationAction): String {
        val label = action.label.lowercase(Locale.getDefault())
        return if (action.status == "undone") "$label undone" else "$label applied"
    }

    /** Parse a web-style ISO-8601 timestamp, or null when missing/malformed. */
    fun parseCreatedAt(value: String?): OffsetDateTime? {
        if (value.isNullOrBlank()) return null
        return runCatching { OffsetDateTime.parse(value) }.getOrNull()
    }

    /** The quick-action prompt chips above the composer (mockup C2). */
    val DEFAULT_PROMPTS: List<String> = listOf(
        "Plan my day",
        "What's next?",
        "Log water",
        "How did I sleep?",
    )

    /**
     * Prompt chips lead with what the time of day usually asks (mockup C2:
     * "Plan my day" on a morning, "What's next?" around midday). The rest keep
     * their seeded order; the first chip is the highlighted one.
     */
    fun promptsFor(now: OffsetDateTime): List<String> {
        val lead = when (now.hour) {
            in 0..10 -> "Plan my day"
            else -> "What's next?"
        }
        return (listOf(lead) + DEFAULT_PROMPTS.filterNot { it == lead })
    }
}
