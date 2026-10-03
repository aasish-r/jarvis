package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

class TodayScheduleTest {
    @Test
    fun onlyPlannedFutureSlotsAreActionable() {
        val slots = listOf(
            TodaySchedule.Slot("past", "09:00", "09:30", "Review", "focus", "planned"),
            TodaySchedule.Slot("now", "10:00", "10:30", "Write", "focus", "planned"),
            TodaySchedule.Slot("later", "11:00", "11:30", "Walk", "personal", "planned"),
            TodaySchedule.Slot("cancelled", "12:00", "12:30", "Old", "focus", "cancelled"),
        )

        val visible = TodaySchedule.visibleSlots(slots, "10:15")

        assertEquals(4, visible.size)
        assertFalse(visible[0].actionable)
        assertTrue(visible[1].actionable)
        assertTrue(visible[2].actionable)
        assertFalse(visible[3].actionable)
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
