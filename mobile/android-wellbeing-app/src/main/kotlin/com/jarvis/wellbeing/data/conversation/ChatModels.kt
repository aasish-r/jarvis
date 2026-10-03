package com.jarvis.wellbeing.data.conversation

import java.time.OffsetDateTime

/**
 * An action the assistant applied during a turn, with its undo state
 * (`ActionOut` on the backend). Reversible writes render a working "Undo …"
 * chip; everything else shows a quiet applied status (mockup A1/B3).
 */
data class ConversationAction(
    val id: String,
    val label: String,
    val status: String,
    val undoable: Boolean,
)

/** A message shown in the chat transcript. `id` is stable for list keys. */
data class ChatMessage(
    val id: String,
    val role: Role,
    val text: String,
    /** Actions applied by this assistant turn, in order (mockup A1/B3). */
    val actions: List<ConversationAction> = emptyList(),
    /** When the turn was persisted, used for the day divider. Null when unknown. */
    val createdAt: OffsetDateTime? = null,
) {
    enum class Role { User, Assistant }
}

/** Everything the chat screen needs to render one frame. */
data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val draft: String = "",
    /** The assistant reply streaming in right now; null when idle. */
    val streamingText: String? = null,
    /** True from send until the first token lands. */
    val thinking: Boolean = false,
    /** True from send until the stream finishes or is stopped. */
    val isStreaming: Boolean = false,
    /** A recoverable failure to surface above the composer. */
    val error: String? = null,
    /** The message text to resend after a failure. */
    val retryMessage: String? = null,
    /** Pending suggestions shown by the bell (mockup C3). */
    val pendingSuggestions: List<PendingSuggestion> = emptyList(),
    /** True while the bottom sheet is over the dimmed thread. */
    val bellOpen: Boolean = false,
    /** Ids currently being approved/dismissed, so their cards can dim. */
    val resolving: Set<String> = emptySet(),
    /** The opening witness block, sourced from today's data (mockup A1/B1). */
    val opening: TranscriptFormat.OpeningWitness? = null,
    /** Quick-action prompt chips above the composer (mockup C2). */
    val prompts: List<String> = emptyList(),
    /** The id of an action being undone, so its chip can dim. */
    val undoingActionId: String? = null,
) {
    val canSend: Boolean get() = !isStreaming && draft.isNotBlank()

    val pendingCount: Int get() = pendingSuggestions.size

    val badge: String? get() = badgeLabel(pendingCount)
}
