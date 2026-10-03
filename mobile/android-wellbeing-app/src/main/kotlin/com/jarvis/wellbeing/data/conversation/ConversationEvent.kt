package com.jarvis.wellbeing.data.conversation

/**
 * One event from the `/api/conversation/turn` SSE stream, mirroring the
 * server's `AssistantEvent` types (`backend/app/ai/assistant.py`) and the
 * frontend's `ConversationEvent` union.
 *
 * The text-bearing events (`thinking | token | reset | done | error`) drive
 * the live reply; `view` / `confirmation` carry the full View Component so the
 * core three render natively and the rest fall back (ADR-0030, #127).
 */
sealed interface ConversationEvent {
    /** The server is about to answer; shown as "Thinking…". */
    data object Thinking : ConversationEvent

    /** An incremental chunk of assistant text, appended to the live reply. */
    data class Token(val text: String) : ConversationEvent

    /** The server retracted the streamed reply and is re-answering. */
    data object Reset : ConversationEvent

    /** A View Component the turn rendered, with its params. */
    data class View(val component: ViewComponent) : ConversationEvent

    /**
     * A confirmation View Component. `pendingActionId` is also carried inside
     * the component's params, but the event keeps it explicit because it is the
     * id the approve/reject calls need.
     */
    data class Confirmation(
        val component: ViewComponent,
        val pendingActionId: String,
    ) : ConversationEvent

    /** Resource effects the turn declared; Android has no cache to invalidate yet. */
    data class DataChanged(val effects: List<String>) : ConversationEvent

    /** The turn was persisted; carries the assistant message id. */
    data class Done(val messageId: String) : ConversationEvent

    /** The turn failed server-side; carries a human-readable reason. */
    data class Error(val message: String) : ConversationEvent
}
