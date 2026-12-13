package com.jarvis.wellbeing.ui.home

import com.jarvis.wellbeing.TodaySchedule
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneOffset
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Home screen 1 rules (#577 AC2–AC5). */
class HomeRowsTest {

    private val tasks = listOf(
        TodaySchedule.Task(id = "t1", title = "Talk about maid", lifeArea = "personal"),
        TodaySchedule.Task(id = "t2", title = "Fish tank clean", lifeArea = "personal", status = "in_progress"),
        TodaySchedule.Task(id = "t3", title = "Fix bugs", lifeArea = "work"),
    )

    @Test
    fun headingReadsTodayWeekdayDayMonth() {
        assertEquals("Today · Sun 13 Dec", HomeRows.heading(LocalDate.parse("2026-12-13")))
    }

    @Test
    fun openRowsCarryAreaAndStartedMeta() {
        val rows = HomeRows.rows(tasks, emptyMap(), emptySet())
        assertEquals(listOf("Personal", "Personal · Started", "Work"), rows.map { it.meta })
        assertTrue(rows.all { it.mark == RowMark.Open })
    }

    @Test
    fun completingCrossesOffInPlace() {
        val rows = HomeRows.rows(tasks, mapOf("t1" to RowMark.Done), emptySet())
        assertEquals(listOf("t1", "t2", "t3"), rows.map { it.id })
        assertEquals(RowMark.Done, rows.first().mark)
    }

    @Test
    fun skipLivesOnlyInTheMenuAndASkippedRowOffersRestore() {
        val open = HomeRows.menuFor(RowMark.Open)
        assertEquals(
            listOf(RowAction.OpenDetails, RowAction.Skip, RowAction.MoveLater, RowAction.Delete),
            open,
        )
        val skipped = HomeRows.rows(tasks, mapOf("t3" to RowMark.Skipped), emptySet()).last()
        assertEquals("Work · Skipped", skipped.meta)
        assertTrue(RowAction.Restore in skipped.menu)
        assertFalse(RowAction.Skip in skipped.menu)
    }

    @Test
    fun serverSkippedRowsArriveMarked() {
        val row = HomeRows.rows(
            listOf(TodaySchedule.Task(id = "s", title = "Janjyam change", lifeArea = "personal", status = "skipped")),
            emptyMap(),
            emptySet(),
        ).single()
        assertEquals(RowMark.Skipped, row.mark)
    }

    @Test
    fun deletedRowsLeaveAtOnceAndComeBackWhenUnhidden() {
        assertEquals(listOf("t1", "t3"), HomeRows.rows(tasks, emptyMap(), setOf("t2")).map { it.id })
        assertEquals(3, HomeRows.rows(tasks, emptyMap(), emptySet()).size)
    }

    @Test
    fun nextLineNamesTheNextSlotAhead() {
        val now = OffsetDateTime.parse("2026-12-13T12:00:00Z")
        val slots = listOf(
            TodaySchedule.Slot("a", "2026-12-13T09:00:00Z", "2026-12-13T10:00:00Z", "Standup", "focus", "done"),
            TodaySchedule.Slot("b", "2026-12-13T19:30:00Z", "2026-12-13T20:00:00Z", "Call home", "event", "planned"),
        )
        assertEquals("Next: Call home 19:30 to 20:00", HomeRows.nextLine(slots, now, ZoneOffset.UTC))
        assertNull(HomeRows.nextLine(slots.take(1), now, ZoneOffset.UTC))
    }
}
