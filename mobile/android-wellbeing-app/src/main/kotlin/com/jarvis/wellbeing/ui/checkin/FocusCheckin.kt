package com.jarvis.wellbeing.ui.checkin

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/**
 * Android-free logic for the focus check-in (mockup C1, #131): the mood
 * selector, the slot's time range, and the turn text an answer posts back into
 * the Conversation. Keeping it here makes the copy and formatting unit-testable
 * without an emulator.
 */
object FocusCheckin {

    /** The three Fraunces-italic mood chips; order matches the mockup. */
    enum class Mood(val label: String) {
        Tired("Tired"),
        Steady("Steady"),
        Energized("Energized"),
    }

    /** Steady is pre-selected in C1. */
    val defaultMood: Mood = Mood.Steady

    private val LOCAL_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("H:mm")

    /** One slot task rendered under the title; mirrors `TaskSummaryOut.title`. */
    data class Task(val id: String, val title: String)

    /** What the check-in screen needs about the focus block. */
    data class Slot(
        val id: String,
        val title: String,
        val startsAt: String?,
        val endsAt: String?,
        val tasks: List<Task>,
        val suggestion: String? = null,
    )

    /**
     * Map a session-resolution `block` object onto [Slot]. The `tasks` array is
     * what the check-in lists (mockup C1, #141); rows without an id or title are
     * skipped, and a missing array means no tasks rather than a failure.
     */
    fun parseBlock(block: org.json.JSONObject): Slot {
        val tasks = ArrayList<Task>()
        block.optJSONArray("tasks")?.let { array ->
            for (i in 0 until array.length()) {
                val task = array.optJSONObject(i) ?: continue
                val id = task.optString("id")
                val title = task.optString("title")
                if (id.isEmpty() || title.isEmpty()) continue
                tasks += Task(id = id, title = title)
            }
        }
        return Slot(
            id = block.optString("id"),
            title = block.optString("title", "Focus session"),
            startsAt = block.optString("starts_at").ifEmpty { null },
            endsAt = block.optString("ends_at").ifEmpty { null },
            tasks = tasks,
            suggestion = block.optString("notes").ifEmpty { null },
        )
    }

    /**
     * "9:00 – 10:30" for the eyebrow, or the start alone when there is no end.
     * Blank times collapse to an empty range.
     */
    fun timeRange(
        startsAt: String?,
        endsAt: String?,
        zone: ZoneId,
    ): String {
        val start = localTime(startsAt, zone)
        val end = localTime(endsAt, zone)
        return when {
            start.isNullOrEmpty() -> ""
            end.isNullOrEmpty() -> start
            else -> "$start \u2013 $end"
        }
    }

    /** "Focus block · 9:00 – 10:30" — the mockup eyebrow. */
    fun eyebrow(slot: Slot, zone: ZoneId): String {
        val range = timeRange(slot.startsAt, slot.endsAt, zone)
        return if (range.isEmpty()) "Focus block" else "Focus block \u00b7 $range"
    }

    /** The slot's planned tasks, falling back to a lone title when none map. */
    fun taskTitles(slot: Slot): List<String> =
        slot.tasks.map { it.title }.filter { it.isNotBlank() }

    /**
     * The turn text posted into the Conversation when Start focus is tapped.
     * Phrased as the user speaking, so the transcript reads as their own reply.
     */
    fun startTurnText(slot: Slot, mood: Mood): String =
        "Starting focus on \"${slot.title}\" \u2014 I'm feeling ${mood.label.lowercase()}."

    /** The turn text for Snooze 10 min. */
    fun snoozeTurnText(slot: Slot): String =
        "Snooze the focus check-in for \"${slot.title}\" by 10 minutes."

    private fun localTime(value: String?, zone: ZoneId): String? {
        if (value.isNullOrBlank()) return null
        return try {
            OffsetDateTime.parse(value).atZoneSameInstant(zone).format(LOCAL_TIME)
        } catch (_: Exception) {
            null
        }
    }
}
