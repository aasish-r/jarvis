package com.jarvis.wellbeing.data.conversation

/**
 * One event from the `/api/conversation/turn` SSE stream, mirroring the
 * server's `AssistantEvent` types (`backend/app/ai/assistant.py`) and the
 * frontend's `ConversationEvent` union.
 *
 * This first slice only needs the text-bearing events (`thinking | token |
 * reset | done | error`) plus `data_changed`; the `view` / `confirmation`
 * events are parsed but rendered in a later ticket (#126).
 */
sealed interface ConversationEvent {
    /** The server is about to answer; shown as "Thinking…". */
    data object Thinking : ConversationEvent

    /** An incremental chunk of assistant text, appended to the live reply. */
    data class Token(val text: String) : ConversationEvent

    /** The server retracted the streamed reply and is re-answering. */
    data object Reset : ConversationEvent

    /** A View Component reference; ignored by the text-only slice. */
    data class View(val componentId: String) : ConversationEvent

    /** A confirmation View Component; ignored by the text-only slice. */
    data class Confirmation(val componentId: String, val pendingActionId: String) : ConversationEvent

    /** Resource effects the turn declared; Android has no cache to invalidate yet. */
    data class DataChanged(val effects: List<String>) : ConversationEvent

    /** The turn was persisted; carries the assistant message id. */
    data class Done(val messageId: String) : ConversationEvent

    /** The turn failed server-side; carries a human-readable reason. */
    data class Error(val message: String) : ConversationEvent
}
