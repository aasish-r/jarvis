package com.jarvis.wellbeing.data.conversation

import org.json.JSONArray
import org.json.JSONObject

/**
 * Pure SSE frame parsing for the Conversation turn stream.
 *
 * The backend emits one `event:` + `data:` frame per event, separated by a
 * blank line (`backend/app/domains/conversation/router.py::_format_sse`), and
 * the transport hands us the decoded text between blank lines. Kept free of
 * Android types so it is exhaustively unit-testable on the JVM.
 */
object SseParser {

    /**
     * Parse one frame into a [ConversationEvent], or null when the frame is
     * empty, has no `event:` line, carries malformed JSON, or names an event we
     * do not model. Unknown events are dropped rather than thrown so a newer
     * server cannot break an older client.
     */
    fun parseFrame(frame: String): ConversationEvent? {
        var eventName = ""
        val dataLines = mutableListOf<String>()
        for (line in frame.split("\n")) {
            if (line.startsWith("event:")) {
                eventName = line.removePrefix("event:").trim()
            } else if (line.startsWith("data:")) {
                // Per the SSE spec multiple data lines join with newlines; strip
                // a single leading space after the colon.
                dataLines.add(line.removePrefix("data:").removePrefix(" "))
            }
        }
        if (eventName.isEmpty()) return null

        val data = dataLines.joinToString("\n")
        val payload: JSONObject? = if (data.isEmpty()) {
            JSONObject()
        } else {
            try {
                JSONObject(data)
            } catch (_: Exception) {
                return null
            }
        }
        if (payload == null) return null

        return when (eventName) {
            "thinking" -> ConversationEvent.Thinking
            "token" -> ConversationEvent.Token(payload.optString("text"))
            "reset" -> ConversationEvent.Reset
            "view" -> payload.viewComponentId()
                ?.let { ConversationEvent.View(it) }
            "confirmation" -> payload.viewComponentId()
                ?.let {
                    ConversationEvent.Confirmation(
                        componentId = it,
                        pendingActionId = payload.optString("pending_action_id"),
                    )
                }
            "data_changed" -> ConversationEvent.DataChanged(payload.effects())
            "done" -> ConversationEvent.Done(payload.optString("message_id"))
            "error" -> ConversationEvent.Error(payload.optString("message"))
            else -> null
        }
    }

    /** The `view.component_id` of a view frame, or null when it is missing. */
    private fun JSONObject.viewComponentId(): String? {
        val view = optJSONObject("view") ?: return null
        val id = view.optString("component_id")
        return id.ifEmpty { null }
    }

    /** The string members of `effects`, tolerating a missing or mistyped list. */
    private fun JSONObject.effects(): List<String> {
        val array: JSONArray = optJSONArray("effects") ?: return emptyList()
        val out = mutableListOf<String>()
        for (i in 0 until array.length()) {
            // `optString` coerces null and numbers, so require a real string.
            if (array.isNull(i)) continue
            val value = array.opt(i)
            if (value is String && value.isNotEmpty()) out.add(value)
        }
        return out
    }
}
