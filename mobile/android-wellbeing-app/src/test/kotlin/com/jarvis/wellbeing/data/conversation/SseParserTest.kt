package com.jarvis.wellbeing.data.conversation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Guards the SSE frame parser against the backend's `_format_sse` shape. */
class SseParserTest {

    @Test
    fun parsesThinkingFrame() {
        val event = SseParser.parseFrame("event: thinking\ndata: {\"type\": \"thinking\"}")
        assertEquals(ConversationEvent.Thinking, event)
    }

    @Test
    fun parsesTokenText() {
        val event = SseParser.parseFrame("event: token\ndata: {\"type\": \"token\", \"text\": \"Hello\"}")
        assertEquals(ConversationEvent.Token("Hello"), event)
    }

    @Test
    fun parsesResetAndDone() {
        assertEquals(ConversationEvent.Reset, SseParser.parseFrame("event: reset\ndata: {\"type\": \"reset\"}"))
        assertEquals(
            ConversationEvent.Done("msg-1"),
            SseParser.parseFrame("event: done\ndata: {\"type\": \"done\", \"message_id\": \"msg-1\"}"),
        )
    }

    @Test
    fun parsesError() {
        val event = SseParser.parseFrame("event: error\ndata: {\"type\": \"error\", \"message\": \"boom\"}")
        assertEquals(ConversationEvent.Error("boom"), event)
    }

    @Test
    fun parsesViewAndConfirmation() {
        val view = "event: view\ndata: {\"type\": \"view\", \"view\": " +
            "{\"component_id\": \"tasks.list\", \"title\": \"Tasks\", " +
            "\"params\": {\"tasks\": []}}}"
        val parsed = SseParser.parseFrame(view)
        assertTrue(parsed is ConversationEvent.View)
        val component = (parsed as ConversationEvent.View).component
        assertEquals("tasks.list", component.componentId)
        assertEquals("Tasks", component.title)

        val confirm = "event: confirmation\ndata: {\"type\": \"confirmation\", " +
            "\"view\": {\"component_id\": \"assistant.confirmation\", \"params\": " +
            "{\"pending_action_id\": \"p1\"}}, \"pending_action_id\": \"p1\"}"
        val confirmed = SseParser.parseFrame(confirm)
        assertTrue(confirmed is ConversationEvent.Confirmation)
        val confirmation = confirmed as ConversationEvent.Confirmation
        assertEquals("assistant.confirmation", confirmation.component.componentId)
        assertEquals("p1", confirmation.pendingActionId)
    }

    @Test
    fun viewCarriesItsParams() {
        val frame = "event: view\ndata: {\"type\": \"view\", \"view\": " +
            "{\"component_id\": \"planner.dayPlan\", \"title\": \"Your day plan\", " +
            "\"params\": {\"date\": \"2026-10-03\"}}}"
        val component = (SseParser.parseFrame(frame) as ConversationEvent.View).component
        assertEquals("2026-10-03", component.params["date"])
    }

    @Test
    fun parsesDataChangedEffects() {
        val frame = "event: data_changed\ndata: {\"type\": \"data_changed\", " +
            "\"effects\": [\"tasks\", \"planner\"]}"
        assertEquals(
            ConversationEvent.DataChanged(listOf("tasks", "planner")),
            SseParser.parseFrame(frame),
        )
    }

    @Test
    fun joinsMultipleDataLines() {
        // Per the SSE spec, data lines join with newlines; the parser must not
        // choke on a frame whose JSON is split across lines.
        val frame = "event: token\ndata: {\"type\": \"token\",\ndata: \"text\": \"hi\"}"
        assertEquals(ConversationEvent.Token("hi"), SseParser.parseFrame(frame))
    }

    @Test
    fun dropsMalformedAndUnknownFrames() {
        assertNull(SseParser.parseFrame(""))
        assertNull(SseParser.parseFrame("data: {\"type\": \"token\"}")) // no event name
        assertNull(SseParser.parseFrame("event: token\ndata: not-json"))
        assertNull(SseParser.parseFrame("event: telemetry\ndata: {}")) // unknown event
    }

    @Test
    fun missingTokenTextIsEmptyRatherThanCrash() {
        assertEquals(ConversationEvent.Token(""), SseParser.parseFrame("event: token\ndata: {}"))
    }

    @Test
    fun viewWithoutComponentIdIsDropped() {
        assertNull(SseParser.parseFrame("event: view\ndata: {\"view\": {}}"))
    }

    @Test
    fun effectsIgnoresNonStrings() {
        val frame = "event: data_changed\ndata: {\"effects\": [\"tasks\", 3, null]}"
        val event = SseParser.parseFrame(frame)
        assertTrue(event is ConversationEvent.DataChanged)
        assertEquals(listOf("tasks"), (event as ConversationEvent.DataChanged).effects)
    }
}
