package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationActionTest {
    @Test
    fun slotStartIsActionable() {
        val slot = mapOf(
            "kind" to "slot_start",
            "slot_id" to "slot-123",
            "title" to "Writing starts soon",
            "body" to "Draft the brief",
        )
        val action = NotificationAction.from(slot)
        assertEquals(NotificationAction.Type.SLOT, action.type)
        assertEquals("slot-123", action.slotId)
        assertEquals("Writing starts soon", action.title)
        assertEquals("Draft the brief", action.body)
        assertTrue(action.hasActions())
    }

    @Test
    fun notificationIdsAndRequestCodesAreDistinct() {
        val first = NotificationAction.from(mapOf("kind" to "slot_start", "slot_id" to "slot-123"))
        val second = NotificationAction.from(mapOf("kind" to "slot_start", "slot_id" to "slot-456"))
        assertNotEquals(first.notificationId(), second.notificationId())
        assertNotEquals(first.requestCode("snooze"), first.requestCode("cancel"))
    }

    @Test
    fun focusCheckinIsNotActionable() {
        val checkin = NotificationAction.from(
            mapOf("kind" to "focus_checkin", "slot_id" to "focus-123"),
        )
        assertEquals(NotificationAction.Type.FOCUS_CHECKIN, checkin.type)
        assertFalse(checkin.hasActions())
    }

    @Test
    fun taskReminderIsGeneric() {
        val reminder = NotificationAction.from(
            mapOf(
                "kind" to "task_reminder",
                "slot_id" to "task-123",
                "title" to "Task starts soon",
                "body" to "Start the report",
            ),
        )
        assertEquals(NotificationAction.Type.GENERIC, reminder.type)
        assertEquals("task_reminder", reminder.kind)
        assertEquals("task-123", reminder.slotId)
        assertEquals("Task starts soon", reminder.title)
        assertEquals("Start the report", reminder.body)
        assertFalse(reminder.hasActions())
    }

    @Test
    fun taskDueIsGeneric() {
        val due = NotificationAction.from(
            mapOf(
                "kind" to "task_due",
                "slot_id" to "task-456",
                "title" to "Task due today",
                "body" to "Finish the report",
            ),
        )
        assertEquals(NotificationAction.Type.GENERIC, due.type)
        assertEquals("task_due", due.kind)
        assertEquals("task-456", due.slotId)
        assertEquals("Task due today", due.title)
        assertEquals("Finish the report", due.body)
        assertFalse(due.hasActions())
    }
}
