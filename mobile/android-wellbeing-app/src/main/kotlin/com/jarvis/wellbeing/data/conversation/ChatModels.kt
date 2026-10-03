package com.jarvis.wellbeing.data.conversation

/** A message shown in the chat transcript. `id` is stable for list keys. */
data class ChatMessage(
    val id: String,
    val role: Role,
    val text: String,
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
) {
    val canSend: Boolean get() = !isStreaming && draft.isNotBlank()

    val pendingCount: Int get() = pendingSuggestions.size

    val badge: String? get() = badgeLabel(pendingCount)
}
