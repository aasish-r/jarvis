package com.jarvis.wellbeing.data.coaching

import java.time.Duration
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import org.json.JSONArray
import org.json.JSONObject

/** One composed segment of the day line; `kind` is `free` for declared free time. */
data class DayLineSegment(val kind: String, val text: String) {
    val isFree: Boolean get() = kind == "free"
}

/**
 * `GET /api/coaching/day-line` (and the `day_line` block of `device/today`).
 *
 * The server composes the line; the phone renders it and never derives a count,
 * a free window or a comparison of its own (#199/#200).
 */
data class CoachingDayLine(
    val date: LocalDate?,
    val asOf: OffsetDateTime?,
    val line: String?,
    val segments: List<DayLineSegment>,
    val zero: Boolean,
) {
    companion object {
        fun parse(json: JSONObject?): CoachingDayLine? {
            if (json == null) return null
            return CoachingDayLine(
                date = parseLocalDate(json.optStringOrNull("date")),
                asOf = json.optStringOrNull("as_of")?.let(::parseInstant),
                line = json.optStringOrNull("line"),
                segments = json.optJSONArray("segments").toSegments(),
                zero = json.optBoolean("zero", false),
            )
        }
    }
}

/** What the row may show, or null when the whole line must be hidden. */
data class DayLineDisplay(
    val text: String,
    /** True when the snapshot is older than [DayLineRules.FRESH_MINUTES]. */
    val stale: Boolean,
    /** "as of 14:05" for a stale snapshot; null when fresh. */
    val asOfLabel: String?,
)

/**
 * The day-line freshness rules (#200, design record §4). The phone is allowed a
 * last-known line only when it is for the same local day and at most two hours
 * old; a stale snapshot loses its `free` segment because declared free time is
 * the first thing a stale read gets wrong. Everything else hides entirely —
 * never a yesterday line, never a zero line, never a retry button.
 */
object DayLineRules {
    /** Beyond this the line hides entirely. */
    const val MAX_AGE_MINUTES = 120L

    /** Beyond this the snapshot is marked "as of" and loses its free segment. */
    const val FRESH_MINUTES = 15L

    fun display(
        line: CoachingDayLine?,
        today: LocalDate,
        now: OffsetDateTime,
    ): DayLineDisplay? {
        if (line == null || line.zero) return null
        if (line.date == null || line.date != today) return null
        val asOf = line.asOf ?: return null
        val ageMinutes = Duration.between(asOf, now).toMinutes().coerceAtLeast(0L)
        if (ageMinutes > MAX_AGE_MINUTES) return null
        val stale = ageMinutes > FRESH_MINUTES
        val text = composedText(line, dropFree = stale) ?: return null
        return DayLineDisplay(
            text = text,
            stale = stale,
            asOfLabel = if (stale) {
                "as of " + asOf.atZoneSameInstant(now.offset).format(CLOCK)
            } else {
                null
            },
        )
    }

    /**
     * The single quiet line. Segments win over a preformatted `line` so a stale
     * snapshot can drop `free`; a server that sends only `line` still renders it
     * (the phone cannot split a sentence it did not compose), marked "as of".
     */
    private fun composedText(line: CoachingDayLine, dropFree: Boolean): String? {
        val segments = line.segments
            .filter { it.text.isNotBlank() }
            .filterNot { dropFree && it.isFree }
        if (segments.isNotEmpty()) return segments.joinToString(" · ") { it.text }
        return line.line?.takeIf { it.isNotBlank() }
    }

    private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
}

private fun JSONArray?.toSegments(): List<DayLineSegment> {
    if (this == null) return emptyList()
    val out = ArrayList<DayLineSegment>(length())
    for (i in 0 until length()) {
        val row = optJSONObject(i) ?: continue
        val text = row.optStringOrNull("text") ?: continue
        out.add(DayLineSegment(kind = row.optString("kind"), text = text))
    }
    return out
}

internal fun parseInstant(value: String?): OffsetDateTime? {
    if (value.isNullOrBlank()) return null
    return runCatching { OffsetDateTime.parse(value) }
        .recoverCatching {
            LocalDate.parse(value)
                .atStartOfDay(ZoneId.systemDefault())
                .toOffsetDateTime()
        }
        .getOrNull()
}

internal fun JSONObject.optStringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return optString(key).takeIf { it.isNotBlank() }
}
