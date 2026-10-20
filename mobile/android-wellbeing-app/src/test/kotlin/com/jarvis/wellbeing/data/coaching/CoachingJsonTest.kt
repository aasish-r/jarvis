package com.jarvis.wellbeing.data.coaching

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The HTTP-free parsing seams for every coaching route (#190/#191): the
 * disposition result, skip, seed, day line, today and preferences payloads. No
 * test touches a socket.
 */
class CoachingJsonTest {

    @Test
    fun parsesADispositionResultWithItsItemNextStepAndDayLine() {
        val result = CoachingJson.parseDispositionResult(
            JSONObject(
                """{"item":{"ref_type":"commitment","ref_id":"c1","status":"moved",
                    "reason":"capacity","title":"Run twice","minutes":null},
                   "next_step":"Shrink next week, or take a capacity week.",
                   "day_line":"3 planned · 1 done"}""",
            ),
        )
        assertEquals(DispositionRefType.Commitment, result.item?.refType)
        assertEquals("c1", result.item?.refId)
        assertEquals("moved", result.item?.status)
        assertEquals(CommitmentReason.Capacity, result.item?.reason)
        assertEquals("Run twice", result.item?.title)
        assertNull(result.item?.minutes)
        assertEquals("Shrink next week, or take a capacity week.", result.nextStep)
        assertEquals("3 planned · 1 done", result.dayLine)
    }

    @Test
    fun aDispositionResultWithoutADayLineIsNullNotInvented() {
        val result = CoachingJson.parseDispositionResult(
            JSONObject("""{"next_step":"One line"}"""),
        )
        assertNull(result.item)
        assertNull(result.dayLine)
        assertEquals("One line", result.nextStep)
    }

    @Test
    fun parsesTheSkipReply() {
        val skip = CoachingJson.parseSkip(
            JSONObject("""{"skipped":true,"suppressed_until":"2026-10-21T00:00:00+01:00"}"""),
        )
        assertTrue(skip.skipped)
        assertEquals("2026-10-21T00:00:00+01:00", skip.suppressedUntil)
    }

    @Test
    fun parsesTheSeededQuestionExactlyAsTheServerSentIt() {
        val seed = CoachingJson.parseSeed(
            JSONObject(
                """{"status":"executed","message_id":"m1",
                    "message":"You said “Run twice this week”. How did it go?"}""",
            ),
        )
        assertEquals("m1", seed.messageId)
        // The phone never composes this sentence; it is the persisted question.
        assertEquals("You said “Run twice this week”. How did it go?", seed.message)
    }

    @Test
    fun parsesTheDayLineRouteThroughItsPureParser() {
        val line = CoachingJson.parseDayLine(
            JSONObject(
                """{"date":"2026-10-20","as_of":"2026-10-20T14:55:00+01:00",
                    "line":null,"zero":true,"segments":[]}""",
            ),
        )
        assertTrue(line.zero)
        assertEquals(0, line.segments.size)
    }

    @Test
    fun aBrokenDayLinePayloadDegradesToAZeroLine() {
        val line = CoachingJson.parseDayLine(JSONObject("{}"))
        assertTrue(line.zero)
        assertNull(line.date)
        assertNull(line.line)
    }

    @Test
    fun parsesDeviceTodayThroughItsPureParser() {
        val snapshot = CoachingJson.parseDeviceToday(
            JSONObject(
                """{"date":"2026-10-20","as_of":"2026-10-20T14:55:00+01:00",
                    "day_line":{"date":"2026-10-20","as_of":"2026-10-20T14:55:00+01:00",
                      "line":"3 planned","zero":false,"segments":[]},
                    "items":[],"digest":{"cap":3,"items":[]}}""",
            ),
        )
        assertEquals("3 planned", snapshot.dayLine?.line)
        assertTrue(snapshot.items.isEmpty())
        assertTrue(snapshot.digest.isEmpty)
    }

    @Test
    fun parsesPreferencesThroughItsPureParser() {
        val preferences = CoachingJson.parsePreferences(
            JSONObject(
                """{"families":{"journal":true,"calendar_timetable":true,
                     "activity_health":false,"cycle":false},
                    "push_level":3,
                    "methods":[{"key":"anchor_if_then","name":"Anchor it","enabled":true}]}""",
            ),
        )
        assertEquals(4, preferences.families.size)
        assertEquals(3, preferences.pushLevel)
        assertEquals("Anchor it", preferences.methods.single().name)
        assertTrue(preferences.methods.single().enabled)
    }

    @Test
    fun seedParsingNeverSubstitutesAMissingMessage() {
        val seed = CoachingJson.parseSeed(JSONObject("""{"status":"executed"}"""))
        assertNull(seed.messageId)
        assertEquals("", seed.message)
        assertFalse(seed.message.isNotEmpty())
    }
}
