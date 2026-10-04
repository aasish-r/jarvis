package com.jarvis.wellbeing.data.cache

import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ConversationAction
import com.jarvis.wellbeing.data.conversation.ViewComponent
import java.time.LocalDate
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure round-trip coverage for the cache mapping (ADR-0031): the models the
 * screens render must survive a trip through the Room columns, including an
 * assistant message's actions and its View Component params.
 */
class OfflineCacheMappingTest {

    @Test
    fun transcriptRoundTripsMessagesActionsAndViews() {
        val message = ChatMessage(
            id = "m1",
            role = ChatMessage.Role.Assistant,
            text = "Logged — that's 4 glasses today.",
            actions = listOf(
                ConversationAction("a1", "logged water", "applied", undoable = true),
                ConversationAction("a2", "noted", "undone", undoable = false),
            ),
            viewComponents = listOf(
                ViewComponent(
                    componentId = "tasks.today",
                    title = "Today's tasks",
                    params = mapOf(
                        "tasks" to JSONArray().put(
                            JSONObject().put("id", "t1").put("title", "Call amma"),
                        ),
                    ),
                ),
            ),
            createdAt = OffsetDateTime.parse("2026-10-03T18:42:00+00:00"),
        )

        val restored = OfflineCacheMapping.toMessages(
            OfflineCacheMapping.toMessageEntities(listOf(message)),
        )

        assertEquals(1, restored.size)
        val back = restored.single()
        assertEquals("m1", back.id)
        assertEquals(ChatMessage.Role.Assistant, back.role)
        assertEquals(message.text, back.text)
        assertEquals(message.createdAt, back.createdAt)
        assertEquals(2, back.actions.size)
        assertEquals("logged water", back.actions[0].label)
        assertTrue(back.actions[0].undoable)
        assertEquals("undone", back.actions[1].status)
        // The View Component params come back as the same JSON structure.
        val task = back.viewComponents.single().params["tasks"] as JSONArray
        assertEquals("t1", task.getJSONObject(0).optString("id"))
    }

    @Test
    fun cachedActionWithoutLabelFallsBackToTheCapabilityName() {
        // A corrupt or legacy row can predate the cache writing `label`. The
        // reader must use the same fallback as the live wire parser — the
        // capability name with its dots opened to spaces — rather than a blank
        // chip, so the two decoders can never drift.
        val row = CachedMessageEntity(
            id = "m1",
            role = "assistant",
            text = "Done.",
            actionsJson = """[{"id":"a1","capability_name":"tasks.create","status":"applied","undoable":false}]""",
            viewsJson = "[]",
            createdAt = null,
            position = 0,
        )

        val action = OfflineCacheMapping.toMessages(listOf(row)).single().actions.single()

        assertEquals("tasks create", action.label)
        assertEquals("applied", action.status)
        assertFalse(action.undoable)
    }

    @Test
    fun cachedActionWithNeitherLabelNorCapabilityYieldsAnEmptyLabel() {
        val row = CachedMessageEntity(
            id = "m1",
            role = "assistant",
            text = "Done.",
            actionsJson = """[{"id":"a1","status":"applied"}]""",
            viewsJson = "[]",
            createdAt = null,
            position = 0,
        )

        assertEquals("", OfflineCacheMapping.toMessages(listOf(row)).single().actions.single().label)
    }

    @Test
    fun transcriptSkipsRowsWithAnUnknownRole() {
        val rows = listOf(
            CachedMessageEntity("m1", "user", "Hello", "[]", "[]", null, 0),
            CachedMessageEntity("m2", "system", "??", "[]", "[]", null, 1),
        )
        assertEquals(listOf("Hello"), OfflineCacheMapping.toMessages(rows).map { it.text })
    }

    @Test
    fun todayRoundTripsSlotsAndTasks() {
        val slots = listOf(
            TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", "2026-10-03T10:30:00+00:00", "Deep work", "focus", "planned"),
            TodaySchedule.Slot("s2", "2026-10-03T11:00:00+00:00", null, "Standup", "personal", "planned"),
        )
        val tasks = listOf(TodaySchedule.Task("t1", "Call amma", "personal", "confirmed", 2))

        val restoredSlots = OfflineCacheMapping.toSlots(OfflineCacheMapping.toSlotEntities(slots))
        val restoredTasks = OfflineCacheMapping.toTasks(OfflineCacheMapping.toTaskEntities(tasks))

        assertEquals(2, restoredSlots.size)
        assertEquals("Deep work", restoredSlots[0].title)
        assertNull(restoredSlots[1].endsAt)
        assertEquals("focus", restoredSlots[0].type)
        assertEquals("Call amma", restoredTasks.single().title)
        assertEquals(2, restoredTasks.single().priority)
    }

    @Test
    fun staleCachedDayIsNotServedAsToday() {
        val now = OffsetDateTime.parse("2026-10-03T12:00:00+00:00")
        val slots = OfflineCacheMapping.toSlotEntities(
            listOf(TodaySchedule.Slot("s1", "2026-10-02T09:00:00+00:00", null, "Old", "focus", "planned")),
        )
        val meta = CacheMetaEntity(CacheMetaEntity.TODAY_KEY, refreshedAt = 1L, date = "2026-10-02")

        val today = OfflineCacheMapping.toToday(
            slots = slots,
            tasks = emptyList(),
            meta = meta,
            date = LocalDate.parse("2026-10-03"),
            now = now,
        )

        assertNull(today)
    }

    @Test
    fun cachedDayForTodayBuildsTheView() {
        val now = OffsetDateTime.parse("2026-10-03T09:30:00+00:00")
        val slots = OfflineCacheMapping.toSlotEntities(
            listOf(
                TodaySchedule.Slot("s1", "2026-10-03T09:00:00+00:00", "2026-10-03T10:30:00+00:00", "Deep work", "focus", "planned"),
                TodaySchedule.Slot("s2", "2026-10-03T15:00:00+00:00", "2026-10-03T16:00:00+00:00", "Review", "focus", "planned"),
            ),
        )
        val meta = CacheMetaEntity(CacheMetaEntity.TODAY_KEY, refreshedAt = 1L, date = "2026-10-03")

        val today = OfflineCacheMapping.toToday(slots, emptyList(), meta, LocalDate.parse("2026-10-03"), now)

        assertEquals("s1", today?.now?.id)
        assertEquals(listOf("s2"), today?.upcoming?.map { it.id })
    }
}
