package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.OffsetDateTime
import java.time.ZoneId

class TodayScheduleTest {
    private val now = OffsetDateTime.parse("2026-10-03T10:15:00Z")

    private fun slot(
        id: String,
        start: String = "2026-10-03T10:00:00Z",
        end: String? = "2026-10-03T10:30:00Z",
        title: String = "Write",
        type: String = "focus",
        status: String = "planned",
    ) = TodaySchedule.Slot(id, start, end, title, type, status)

    @Test
    fun parseReadsBareArrayAndWrapper() {
        val bare = TodaySchedule.parse(
            """[{"id":"a","title":"Write","starts_at":"2026-10-03T10:00:00Z",""" +
                """"ends_at":"2026-10-03T10:30:00Z","block_type":"focus","status":"planned"}]""",
        )
        assertEquals(1, bare.size)
        assertEquals("a", bare[0].id)
        assertEquals("focus", bare[0].type)

        val wrapped = TodaySchedule.parse("""{"slots":[{"id":"b","starts_at":"2026-10-03T11:00:00Z"}]}""")
        assertEquals(1, wrapped.size)
        assertEquals("b", wrapped[0].id)
        assertNull(wrapped[0].endsAt)
        assertEquals("planned", wrapped[0].status)
    }

    @Test
    fun parseSkipsRowsWithoutAnIdOrStart() {
        val slots = TodaySchedule.parse(
            """[{"id":"","starts_at":"2026-10-03T11:00:00Z"},""" +
                """{"id":"b"},{"id":"c","starts_at":"2026-10-03T12:00:00Z"}]""",
        )
        assertEquals(listOf("c"), slots.map { it.id })
    }

    @Test
    fun parseToleratesGarbageQuietly() {
        assertTrue(TodaySchedule.parse("").isEmpty())
        assertTrue(TodaySchedule.parse("not json").isEmpty())
    }

    @Test
    fun buildViewSplitsNowUpcomingAndTasks() {
        val slots = listOf(
            slot("past", start = "2026-10-03T09:00:00Z", end = "2026-10-03T09:30:00Z"),
            slot("now", start = "2026-10-03T10:00:00Z", end = "2026-10-03T10:30:00Z"),
            slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
            slot("task", start = "2026-10-03T18:00:00Z", end = null, type = "task"),
            slot("done", status = "done"),
            slot("cancelled", start = "2026-10-03T12:00:00Z", status = "cancelled"),
        )

        val view = TodaySchedule.buildView(slots, now)

        assertEquals("now", view.now?.id)
        assertEquals(listOf("later"), view.upcoming.map { it.id })
        assertEquals(listOf("task"), view.tasks.map { it.id })
    }

    @Test
    fun buildViewPrefersServerInProgressAndSortsUpcoming() {
        val slots = listOf(
            slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
            slot("live", start = "2026-10-03T09:00:00Z", end = "2026-10-03T09:30:00Z", status = "in_progress"),
            slot("soon", start = "2026-10-03T10:30:00Z", end = "2026-10-03T11:00:00Z"),
        )

        val view = TodaySchedule.buildView(slots, now)

        assertEquals("live", view.now?.id)
        assertEquals(listOf("soon", "later"), view.upcoming.map { it.id })
    }

    @Test
    fun buildViewHasNothingToShowWhenOnlyPastSlots() {
        val view = TodaySchedule.buildView(
            listOf(slot("past", start = "2026-10-03T08:00:00Z", end = "2026-10-03T08:30:00Z")),
            now,
        )
        assertNull(view.now)
        assertTrue(view.upcoming.isEmpty())
        assertTrue(view.tasks.isEmpty())
        assertTrue(view.isEmpty)
    }

    @Test
    fun statusLineNarratesTimeLeftForTheActiveSlot() {
        assertEquals(
            "In progress · 15 min left",
            TodaySchedule.statusLine(
                slot("now", start = "2026-10-03T10:00:00Z", end = "2026-10-03T10:30:00Z"),
                now,
            ),
        )
        assertEquals(
            "Starting in 45 min",
            TodaySchedule.statusLine(
                slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
                now,
            ),
        )
    }

    @Test
    fun dateEyebrowReadsAsAWeekdayAndMonth() {
        assertEquals(
            "Saturday · October 3",
            TodaySchedule.dateEyebrow(OffsetDateTime.parse("2026-10-03T10:15:00Z")),
        )
    }

    @Test
    fun formatRangeUsesTheRequestedZone() {
        assertEquals(
            "15:30 – 16:00",
            TodaySchedule.formatRange(
                "2026-08-29T10:00:00Z",
                "2026-08-29T10:30:00Z",
                ZoneId.of("Asia/Kolkata"),
            ),
        )
        assertEquals(
            "9:00",
            TodaySchedule.formatRange("2026-08-29T03:30:00Z", null, ZoneId.of("Asia/Kolkata")),
        )
    }

    @Test
    fun formatLocalTimeConvertsToTheRequestedZone() {
        assertEquals(
            "15:30",
            TodaySchedule.formatLocalTime("2026-08-29T10:00:00Z", ZoneId.of("Asia/Kolkata")),
        )
        assertEquals(
            "06:00",
            TodaySchedule.formatLocalTime("2026-08-29T10:00:00+00:00", ZoneId.of("America/New_York")),
        )
    }
}
