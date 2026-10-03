package com.jarvis.wellbeing.data.conversation

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure-logic coverage for the bell's suggestion card: parsing the pending
 * payload, the high-priority and goal-link rules (web §5.4), the metadata row,
 * relative time, and the capped badge label.
 */
class PendingSuggestionTest {

    @Test
    fun parsesSuggestionFromConversationPayload() {
        val pending = ConversationClient.parsePending(
            JSONObject(
                """
                {"id":"c1","messages":[],"pending_suggestions":[
                  {"id":"s1","type":"task","body_text":"Call amma at 9 pm",
                   "parsed_data":{"priority":2},
                   "goal_id":null,"goal_name":null,
                   "input_source_id":null,"created_at":"2026-10-03T18:40:00+00:00"}
                ]}
                """.trimIndent(),
            ),
        )

        assertEquals(1, pending.size)
        val suggestion = pending.single()
        assertEquals("s1", suggestion.id)
        assertEquals("task", suggestion.type)
        assertEquals("Call amma at 9 pm", suggestion.bodyText)
        assertFalse(suggestion.isHighPriority)
        assertNull(suggestion.goalLink)
    }

    @Test
    fun aShellWithNoPendingFieldYieldsAnEmptyList() {
        val pending = ConversationClient.parsePending(JSONObject("""{"id":"c1","messages":[]}"""))
        assertTrue(pending.isEmpty())
    }

    @Test
    fun highPriorityIsLevelsFourAndFiveOnly() {
        fun card(priority: Any?) = suggestion(parsedData = mapOf("priority" to priority))

        assertFalse(card(3).isHighPriority)
        assertTrue(card(4).isHighPriority)
        assertTrue(card(5).isHighPriority)
        // Missing or non-numeric priority is never high (levels 1–3 hidden).
        assertFalse(card(null).isHighPriority)
        assertFalse(card("high").isHighPriority)
    }

    @Test
    fun goalLinkShowsOnlyWhenLinked() {
        assertNull(suggestion(goalName = null).goalLink)
        assertNull(suggestion(goalName = "  ").goalLink)
        assertEquals("Ship Jarvis MVP", suggestion(goalName = "Ship Jarvis MVP").goalLink)
    }

    @Test
    fun metadataRowReadsTypeSourceAndAge() {
        val now = 1_791_053_400_000L // 2026-10-03T18:50:00Z
        val linked = suggestion(
            createdAt = "2026-10-03T18:40:00+00:00",
            inputSourceId = "journal-1",
        )
        assertEquals("TASK · from journal · 10m ago", linked.metadataRow(now))
        assertEquals("TASK · 10m ago", suggestion(
            createdAt = "2026-10-03T18:40:00+00:00",
        ).metadataRow(now))
    }

    @Test
    fun timeAgoBucketsMinutesHoursAndDays() {
        val base = 1_791_053_400_000L
        assertEquals("just now", formatTimeAgo("2026-10-03T18:50:00+00:00", base))
        assertEquals("5m ago", formatTimeAgo("2026-10-03T18:45:00+00:00", base))
        assertEquals("2h ago", formatTimeAgo("2026-10-03T16:50:00+00:00", base))
        assertEquals("3d ago", formatTimeAgo("2026-09-30T18:50:00+00:00", base))
        // A missing or unparseable timestamp degrades to "just now", never blank.
        assertEquals("just now", formatTimeAgo(null, base))
        assertEquals("just now", formatTimeAgo("not-a-date", base))
    }

    @Test
    fun badgeHidesAtZeroAndCapsAtNinePlus() {
        assertNull(badgeLabel(0))
        assertNull(badgeLabel(-1))
        assertEquals("1", badgeLabel(1))
        assertEquals("9", badgeLabel(9))
        assertEquals("9+", badgeLabel(10))
    }

    private fun suggestion(
        parsedData: Map<String, Any?> = emptyMap(),
        goalName: String? = null,
        inputSourceId: String? = null,
        createdAt: String = "2026-10-03T18:40:00+00:00",
    ) = PendingSuggestion(
        id = "s1",
        type = "task",
        bodyText = "Call amma at 9 pm",
        parsedData = parsedData,
        goalName = goalName,
        inputSourceId = inputSourceId,
        createdAt = createdAt,
    )
}
