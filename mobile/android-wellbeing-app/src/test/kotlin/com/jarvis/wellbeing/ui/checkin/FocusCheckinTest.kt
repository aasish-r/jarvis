package com.jarvis.wellbeing.ui.checkin

import java.time.ZoneId
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FocusCheckinTest {

    private val zone = ZoneId.of("America/New_York")

    private fun slot(
        title: String = "Deep work — API redesign",
        startsAt: String? = "2026-10-03T13:00:00+00:00",
        endsAt: String? = "2026-10-03T14:30:00+00:00",
        tasks: List<FocusCheckin.Task> = listOf(
            FocusCheckin.Task("t1", "Review existing API endpoints"),
            FocusCheckin.Task("t2", "Draft the Conversation schema"),
        ),
    ) = FocusCheckin.Slot(
        id = "slot-1",
        title = title,
        startsAt = startsAt,
        endsAt = endsAt,
        tasks = tasks,
    )

    @Test
    fun timeRangeRendersLocalStartAndEnd() {
        // 13:00 UTC == 9:00 America/New_York (October, EDT).
        assertEquals("9:00 \u2013 10:30", FocusCheckin.timeRange(slot().startsAt, slot().endsAt, zone))
    }

    @Test
    fun timeRangeFallsBackToStartWhenNoEnd() {
        assertEquals("9:00", FocusCheckin.timeRange(slot().startsAt, null, zone))
    }

    @Test
    fun timeRangeIsEmptyWhenUnparseable() {
        assertEquals("", FocusCheckin.timeRange(null, null, zone))
    }

    @Test
    fun eyebrowCombinesLabelAndRange() {
        assertEquals("Focus block \u00b7 9:00 \u2013 10:30", FocusCheckin.eyebrow(slot(), zone))
    }

    @Test
    fun eyebrowDropsRangeWhenUnknown() {
        assertEquals("Focus block", FocusCheckin.eyebrow(slot(startsAt = null, endsAt = null), zone))
    }

    @Test
    fun taskTitlesKeepOrderAndDropBlanks() {
        val titles = FocusCheckin.taskTitles(
            slot(tasks = listOf(
                FocusCheckin.Task("t1", "First"),
                FocusCheckin.Task("t2", ""),
                FocusCheckin.Task("t3", "Third"),
            )),
        )
        assertEquals(listOf("First", "Third"), titles)
    }

    @Test
    fun startTurnTextNamesSlotAndMood() {
        val text = FocusCheckin.startTurnText(slot(), FocusCheckin.Mood.Energized)
        assertTrue(text.contains("Deep work — API redesign"))
        assertTrue(text.contains("energized"))
    }

    @Test
    fun snoozeTurnTextNamesSlot() {
        assertTrue(FocusCheckin.snoozeTurnText(slot()).contains("Deep work — API redesign"))
    }

    @Test
    fun defaultMoodIsSteady() {
        assertEquals(FocusCheckin.Mood.Steady, FocusCheckin.defaultMood)
    }

    @Test
    fun moodsMatchMockupChipOrder() {
        assertEquals(
            listOf("Tired", "Steady", "Energized"),
            FocusCheckin.Mood.entries.map { it.label },
        )
    }

    @Test
    fun parseBlockReadsTheSlotsTasksFromThePayload() {
        val slot = FocusCheckin.parseBlock(
            org.json.JSONObject(
                """{"id":"slot-1","title":"Deep work","starts_at":"2026-10-03T13:00:00+00:00",""" +
                    """"ends_at":"2026-10-03T14:30:00+00:00","notes":"keep it small",""" +
                    """"tasks":[{"id":"t1","title":"Review endpoints"},{"id":"t2","title":"Draft schema"}]}""",
            ),
        )

        assertEquals("slot-1", slot.id)
        assertEquals("Deep work", slot.title)
        assertEquals("keep it small", slot.suggestion)
        assertEquals(listOf("Review endpoints", "Draft schema"), FocusCheckin.taskTitles(slot))
    }

    @Test
    fun parseBlockSkipsMalformedTasksAndDefaultsTitle() {
        val slot = FocusCheckin.parseBlock(
            org.json.JSONObject(
                """{"id":"slot-2","tasks":[{"id":"t1","title":""},{"id":"","title":"x"},""" +
                    """{"id":"t3","title":"Keep me"}]}""",
            ),
        )

        assertEquals("Focus session", slot.title)
        assertEquals(listOf("Keep me"), FocusCheckin.taskTitles(slot))
    }
}
