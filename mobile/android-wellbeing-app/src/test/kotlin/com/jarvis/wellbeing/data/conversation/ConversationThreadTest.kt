package com.jarvis.wellbeing.data.conversation

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Coverage for reading the persisted transcript out of `GET /api/conversation`:
 * roles, actions with their undo state, timestamps, and malformed-row tolerance.
 */
class ConversationThreadTest {

    @Test
    fun parsesMessagesWithTheirActionsAndTimestamps() {
        val messages = ConversationClient.parseThread(
            JSONObject(
                """
                {"id":"c1","messages":[
                  {"id":"m1","role":"user","content":"Log a glass of water",
                   "actions":[],"created_at":"2026-10-03T18:40:00+00:00"},
                  {"id":"m2","role":"assistant","content":"Logged — that's 4 glasses today.",
                   "view_references":[],
                   "actions":[
                     {"id":"a1","capability_name":"nutrition.log_water","label":"logged water",
                      "status":"applied","undoable":true}
                   ],
                   "created_at":"2026-10-03T18:41:00+00:00"}
                ]}
                """.trimIndent(),
            ),
        )

        assertEquals(2, messages.size)
        assertEquals(ChatMessage.Role.User, messages[0].role)
        assertTrue(messages[0].actions.isEmpty())
        assertEquals(
            java.time.OffsetDateTime.parse("2026-10-03T18:40:00+00:00"),
            messages[0].createdAt,
        )

        val reply = messages[1]
        assertEquals(ChatMessage.Role.Assistant, reply.role)
        assertEquals("Logged — that's 4 glasses today.", reply.text)
        assertEquals(1, reply.actions.size)
        val action = reply.actions.single()
        assertEquals("a1", action.id)
        assertEquals("logged water", action.label)
        assertEquals("applied", action.status)
        assertTrue(action.undoable)
    }

    @Test
    fun labelFallsBackToTheCapabilityNameWhenAbsent() {
        val messages = ConversationClient.parseThread(
            JSONObject(
                """
                {"id":"c1","messages":[{"id":"m1","role":"assistant","content":"Done.",
                 "actions":[{"id":"a1","capability_name":"tasks.create","status":"applied",
                 "undoable":false}],"created_at":"2026-10-03T18:41:00+00:00"}]}
                """.trimIndent(),
            ),
        )
        assertEquals("tasks create", messages.single().actions.single().label)
    }

    @Test
    fun shellWithoutMessagesYieldsAnEmptyList() {
        assertTrue(ConversationClient.parseThread(JSONObject("""{"id":"c1","messages":[]}""")).isEmpty())
        assertTrue(ConversationClient.parseThread(JSONObject("""{"id":"c1"}""")).isEmpty())
    }

    @Test
    fun malformedRowsAreSkippedQuietly() {
        val messages = ConversationClient.parseThread(
            JSONObject(
                """
                {"id":"c1","messages":[
                  {"role":"user","content":"no id"},
                  {"id":"m2","role":"system","content":"unknown role"},
                  {"id":"m3","role":"assistant","content":"kept"}
                ]}
                """.trimIndent(),
            ),
        )
        assertEquals(1, messages.size)
        assertEquals("m3", messages.single().id)
        assertNull(messages.single().createdAt)
        assertTrue(messages.single().actions.isEmpty())
    }

    @Test
    fun parsesViewReferencesIntoComponents() {
        val messages = ConversationClient.parseThread(
            JSONObject(
                """
                {"id":"c1","messages":[
                  {"id":"m1","role":"assistant","content":"Five things due.",
                   "view_references":[
                     {"component_id":"tasks.list","title":"Task list",
                      "params":{"tasks":[{"id":"t1","title":"Call amma"}]}}
                   ]}
                ]}
                """.trimIndent(),
            ),
        )
        val views = messages.single().viewComponents
        assertEquals(1, views.size)
        assertEquals("tasks.list", views.single().componentId)
        assertEquals(1, viewComponentTaskItems(views.single().params).size)
    }

    @Test
    fun anAppliedInvokeReturnsExecutedWithoutAConfirmation() {
        val outcome = ConversationClient.parseActionOutcome(
            JSONObject("""{"status":"executed","message_id":"m1","views":[]}"""),
        )
        assertEquals("executed", outcome.status)
        assertFalse(outcome.needsConfirmation)
        assertNull(outcome.confirmation)
    }

    @Test
    fun aStagedInvokeReturnsItsInlineConfirmation() {
        val outcome = ConversationClient.parseActionOutcome(
            JSONObject(
                """
                {"status":"pending","pending_action_id":"p1","views":[
                  {"component_id":"assistant.confirmation","title":"Confirm action",
                   "params":{"pending_action_id":"p1","summary":"delete 3 tasks"}}
                ]}
                """.trimIndent(),
            ),
        )
        assertTrue(outcome.needsConfirmation)
        assertEquals("p1", outcome.pendingActionId)
        assertEquals("assistant.confirmation", outcome.confirmation?.componentId)
    }
}
