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

    // ---------------------------------------------------------------------
    // #139: deep-link parity with the backend FCM contract. The backend
    // always sends `url` (channels/fcm.py); `kind` decides the actionable
    // shape and `url` is the authoritative screen.
    // ---------------------------------------------------------------------

    @Test
    fun slotLeadAndStartDeepLinkToToday() {
        for (kind in listOf("slot_lead", "slot_start")) {
            val action = NotificationAction.from(
                mapOf(
                    "kind" to kind,
                    "slot_id" to "slot-1",
                    "url" to "/planner?slot_id=slot-1",
                ),
            )
            assertEquals(NotificationAction.Type.SLOT, action.type)
            assertEquals(NotificationAction.Destination.TODAY, action.destination())
            assertEquals("/planner", action.urlPath())
            assertTrue(action.hasActions())
        }
    }

    @Test
    fun taskDueAndReminderDeepLinkToToday() {
        for (kind in listOf("task_due", "task_reminder")) {
            val action = NotificationAction.from(
                mapOf(
                    "kind" to kind,
                    "slot_id" to "task-1",
                    "url" to "/tasks?task_id=task-1",
                ),
            )
            assertEquals(NotificationAction.Type.GENERIC, action.type)
            assertEquals(NotificationAction.Destination.TODAY, action.destination())
            assertEquals("/tasks", action.urlPath())
            assertFalse(action.hasActions())
        }
    }

    @Test
    fun focusCheckinDeepLinksToCheckin() {
        val action = NotificationAction.from(
            mapOf(
                "kind" to "focus_checkin",
                "slot_id" to "slot-9",
                "url" to "/?slot_id=slot-9",
            ),
        )
        assertEquals(NotificationAction.Type.FOCUS_CHECKIN, action.type)
        assertEquals(NotificationAction.Destination.FOCUS_CHECKIN, action.destination())
    }

    @Test
    fun unknownKindWithoutUrlFallsBackToChat() {
        val action = NotificationAction.from(mapOf("kind" to "weekly_reflection_ready"))
        assertEquals(NotificationAction.Destination.CHAT, action.destination())
    }

    @Test
    fun urlPathToleratesMissingAndPathOnlyUrls() {
        assertEquals(null, NotificationAction.from(mapOf("kind" to "task_due")).urlPath())
        assertEquals(
            "/tasks",
            NotificationAction.from(mapOf("kind" to "task_due", "url" to "/tasks?task_id=1")).urlPath(),
        )
    }

    @Test
    fun financeRenewalPushOpensThatSuggestionInChat() {
        val action = NotificationAction.from(
            mapOf("kind" to "finance_renewal", "url" to "/?suggestion=sugg-9"),
        )
        assertEquals(NotificationAction.Type.GENERIC, action.type)
        assertEquals(NotificationAction.Destination.OPEN_SUGGESTION, action.destination())
        assertEquals("sugg-9", action.suggestionId())
        assertEquals(
            NotificationAction.Destination.OPEN_SUGGESTION,
            NotificationAction.routeDestination(
                destinationExtra = NotificationAction.Destination.OPEN_SUGGESTION.name,
                typeExtra = null,
            ),
        )
    }

    @Test
    fun anyUrlCarryingASuggestionParamOpensIt() {
        val action = NotificationAction.from(
            mapOf("kind" to "finance_review", "url" to "/?suggestion=a%20b&x=1"),
        )
        assertEquals(NotificationAction.Destination.OPEN_SUGGESTION, action.destination())
        assertEquals("a b", action.suggestionId())
        assertEquals("s2", NotificationAction.suggestionIdFromUrl("/chat?x=1&suggestion=s2#top"))
        assertEquals(null, NotificationAction.suggestionIdFromUrl("/?suggestion="))
        assertEquals(null, NotificationAction.suggestionIdFromUrl("/tasks?task_id=1"))
        assertEquals(null, NotificationAction.suggestionIdFromUrl(null))
    }

    @Test
    fun aRenewalPushWithoutAnIdStillLandsOnChat() {
        val action = NotificationAction.from(mapOf("kind" to "finance_renewal", "url" to "/"))
        assertEquals(NotificationAction.Destination.CHAT, action.destination())
    }

    @Test
    fun coachingCheckBackRoutesToChatWithASeed() {
        val action = NotificationAction.from(
            mapOf(
                "kind" to "coaching_check_back",
                "check_back_id" to "sugg-1",
                "url" to "/",
            ),
        )
        // The notification is a transport for a suggestion, not a new inbox row.
        assertEquals(NotificationAction.Type.GENERIC, action.type)
        assertEquals(
            NotificationAction.Destination.COACHING_CHECK_BACK,
            action.destination(),
        )
        assertFalse(action.hasActions())
        assertEquals(
            NotificationAction.Destination.COACHING_CHECK_BACK,
            NotificationAction.routeDestination(
                destinationExtra = NotificationAction.Destination.COACHING_CHECK_BACK.name,
                typeExtra = null,
            ),
        )
    }

    @Test
    fun routePrefersExplicitDestinationExtra() {
        assertEquals(
            NotificationAction.Destination.TODAY,
            NotificationAction.routeDestination(
                destinationExtra = NotificationAction.Destination.TODAY.name,
                typeExtra = null,
            ),
        )
        assertEquals(
            NotificationAction.Destination.FOCUS_CHECKIN,
            NotificationAction.routeDestination(
                destinationExtra = null,
                typeExtra = NotificationAction.Type.FOCUS_CHECKIN.name,
            ),
        )
        assertEquals(
            NotificationAction.Destination.CHAT,
            NotificationAction.routeDestination(destinationExtra = "not-a-destination", typeExtra = null),
        )
    }
}
