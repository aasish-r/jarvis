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
    /**
     * View Components this message rendered, in order (ADR-0030). Persisted
     * alongside the message, so a reload rebuilds the native cards.
     */
    val viewComponents: List<ViewComponent> = emptyList(),
    /** When the turn was persisted, used for the day divider. Null when unknown. */
    val createdAt: OffsetDateTime? = null,
    /**
     * A photo attached to this user turn (#137), rendered above the text. Local
     * and optimistic for now: the Conversation turn API cannot yet carry an
     * attachment, so the transcript image is not reloaded from the server.
     */
    val attachment: PendingAttachment? = null,
) {
    enum class Role { User, Assistant }
}

/** Everything the chat screen needs to render one frame. */
data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val draft: String = "",
    /** The assistant reply streaming in right now; null when idle. */
    val streamingText: String? = null,
    /** View Components that arrived during the live turn (ADR-0030). */
    val streamingViews: List<ViewComponent> = emptyList(),
    /** True from send until the first token lands. */
    val thinking: Boolean = false,
    /** True from send until the stream finishes or is stopped. */
    val isStreaming: Boolean = false,
    /** A recoverable failure to surface above the composer. */
    val error: String? = null,
    /** The message text to resend after a failure. */
    val retryMessage: String? = null,
    /** The attachment to resend after a failure (#137); null for text-only turns. */
    val retryAttachment: PendingAttachment? = null,
    /** The attachment state of the composer (#137). */
    val attachment: AttachmentSlot = AttachmentSlot.Empty,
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
    /**
     * Per-task row state for the native TaskList cards (ADR-0030), keyed by
     * task id. A completed row renders struck-through; an in-flight row dims.
     */
    val taskRows: Map<String, TaskRowState> = emptyMap(),
    /**
     * Per-block state for the native Planner card, keyed by the owning message
     * id plus block index (`"$messageId:$index"`) so two plans in one thread do
     * not collide.
     */
    val planBlocks: Map<String, PlanBlockState> = emptyMap(),
    /**
     * Per-confirmation state, keyed by pending-action id: whether approve/
     * reject is in flight and, once resolved, that it was handled.
     */
    val confirmations: Map<String, ConfirmationState> = emptyMap(),
    /**
     * The no-loss journal fallback for a turn that applied no Capability (#138):
     * the preserved user text plus its offer/dismiss/save state. Null when the
     * last turn was actionable or has not completed.
     */
    val journalFallback: JournalFallback? = null,
    /**
     * True when the device has no validated network (ADR-0031). The transcript
     * shown is then the read-only cache, and sending is disabled with a quiet
     * inline notice rather than a hard error — every new action needs network.
     */
    val offline: Boolean = false,
) {
    val canSend: Boolean
        get() = !offline && !isStreaming && (draft.isNotBlank() || hasAttachment)

    /** True when a picked photo is waiting to be sent (#137). */
    val hasAttachment: Boolean get() = attachment is AttachmentSlot.Selected

    val pendingCount: Int get() = pendingSuggestions.size

    val badge: String? get() = badgeLabel(pendingCount)

    fun taskRow(id: String): TaskRowState = taskRows[id] ?: TaskRowState.Idle

    fun planBlock(key: String): PlanBlockState = planBlocks[key] ?: PlanBlockState.Pending

    fun confirmation(id: String): ConfirmationState =
        confirmations[id] ?: ConfirmationState.Idle
}

/** The render state of one TaskList row (ADR-0030). */
enum class TaskRowState { Idle, Completing, Completed, Failed }

/** The render state of one Planner block (ADR-0030). */
enum class PlanBlockState { Pending, Accepting, Accepted, Rejected }

/** The render state of one inline confirmation (ADR-0030). */
enum class ConfirmationState { Idle, Resolving, Handled, Failed }
