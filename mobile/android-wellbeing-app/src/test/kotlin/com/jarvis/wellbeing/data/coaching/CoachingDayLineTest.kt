package com.jarvis.wellbeing.data.coaching

import java.time.LocalDate
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The day line's freshness and zero rules (#200, design record §4): show only
 * today's line within two hours, drop declared free time from a stale snapshot,
 * and hide entirely at zero or on another day. Never a retry, never yesterday.
 */
class CoachingDayLineTest {
    private val today = LocalDate.parse("2026-10-20")
    private val now = OffsetDateTime.parse("2026-10-20T15:00:00+01:00")

    @Test
    fun parsesSegmentsLineAsOfAndZero() {
        val line = CoachingDayLine.parse(
            JSONObject(
                """{"date":"2026-10-20","as_of":"2026-10-20T14:55:00+01:00",
                    "line":"3 planned · 1 done","zero":false,
                    "segments":[{"kind":"planned","text":"3 planned"},
                      {"kind":"done","text":"1 done"},
                      {"kind":"free","text":"2h free"}]}""",
            ),
        )
        assertNotNull(line)
        assertEquals(today, line!!.date)
        assertEquals(3, line.segments.size)
        assertEquals("free", line.segments.last().kind)
        assertFalse(line.zero)
    }

    @Test
    fun aFreshLineJoinsSegmentsWithTheFreeSegment() {
        val display = DayLineRules.display(
            line(
                asOf = now.minusMinutes(2),
                segments = listOf("planned" to "3 planned", "free" to "2h free"),
            ),
            today,
            now,
        )
        assertNotNull(display)
        assertEquals("3 planned · 2h free", display!!.text)
        assertFalse(display.stale)
        assertNull(display.asOfLabel)
    }

    @Test
    fun aStaleLineDropsFreeAndSaysAsOf() {
        val display = DayLineRules.display(
            line(
                asOf = now.minusMinutes(45),
                segments = listOf("planned" to "3 planned", "free" to "2h free"),
            ),
            today,
            now,
        )
        assertNotNull(display)
        assertEquals("3 planned", display!!.text)
        assertTrue(display.stale)
        assertEquals("as of 14:15", display.asOfLabel)
    }

    @Test
    fun aLineOlderThanTwoHoursHidesEntirely() {
        assertNull(
            DayLineRules.display(line(asOf = now.minusMinutes(121)), today, now),
        )
        assertNotNull(
            DayLineRules.display(line(asOf = now.minusMinutes(120)), today, now),
        )
    }

    @Test
    fun aZeroLineHidesAndSoDoesAnotherDay() {
        assertNull(DayLineRules.display(line(asOf = now, zero = true), today, now))
        assertNull(
            DayLineRules.display(
                line(asOf = now, date = today.minusDays(1)),
                today,
                now,
            ),
        )
    }

    @Test
    fun aMalformedReadHidesRatherThanGuessingFreshness() {
        // No date or no as_of cannot be proven fresh, so it is not shown.
        assertNull(DayLineRules.display(line(asOf = null), today, now))
        assertNull(DayLineRules.display(line(asOf = now, date = null), today, now))
        assertNull(DayLineRules.display(null, today, now))
    }

    @Test
    fun aPreformattedLineStillRendersWhenTheServerSentNoSegments() {
        val display = DayLineRules.display(
            CoachingDayLine(
                date = today,
                asOf = now.minusMinutes(30),
                line = "3 planned · 1 done",
                segments = emptyList(),
                zero = false,
            ),
            today,
            now,
        )
        assertNotNull(display)
        assertEquals("3 planned · 1 done", display!!.text)
        assertEquals("as of 14:30", display.asOfLabel)
    }

    @Test
    fun anEmptyLineHidesEvenWhenTheReadIsFresh() {
        assertNull(
            DayLineRules.display(
                CoachingDayLine(
                    date = today,
                    asOf = now,
                    line = "   ",
                    segments = emptyList(),
                    zero = false,
                ),
                today,
                now,
            ),
        )
    }

    private fun line(
        asOf: OffsetDateTime?,
        date: LocalDate? = today,
        zero: Boolean = false,
        segments: List<Pair<String, String>> = listOf("planned" to "3 planned"),
    ): CoachingDayLine = CoachingDayLine(
        date = date,
        asOf = asOf,
        line = null,
        segments = segments.map { (kind, text) -> DayLineSegment(kind, text) },
        zero = zero,
    )
}
