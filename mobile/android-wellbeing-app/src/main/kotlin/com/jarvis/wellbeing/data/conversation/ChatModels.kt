package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.data.coaching.SeedDispositionCard
import java.time.OffsetDateTime
import org.json.JSONObject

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
) {
    /** The action's wire shape, so the offline cache re-reads what the wire sent. */
    fun toJson(): JSONObject = JSONObject()
        .put("id", id)
        .put("label", label)
        .put("status", status)
        .put("undoable", undoable)

    companion object {
        /**
         * Parse one action row (`ActionOut` on the backend). A row missing an id
         * is not an action we can undo or key, so it yields null and the caller
         * skips it. A missing [label] falls back to the capability name with its
         * dots opened to spaces (`tasks.create` -> `tasks create`) — the quiet
         * label the live parser has always shown; a row with neither yields an
         * empty label rather than failing.
         *
         * The live thread parser and the offline cache reader both go through
         * this one factory, so their fallback can never drift apart.
         */
        fun fromJson(json: JSONObject): ConversationAction? {
            val id = json.optString("id")
            if (id.isEmpty()) return null
            return ConversationAction(
                id = id,
                label = json.optString("label").ifEmpty {
                    json.optString("capability_name").replace(".", " ")
                },
                status = json.optString("status", "applied"),
                undoable = json.optBoolean("undoable", false),
            )
        }
    }
}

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
     * A photo attached to this user turn (#137), rendered above the text. The
     * turn carries the image inline as base64, but the persisted transcript
     * does not return it yet, so a reloaded message shows text only.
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
    /**
     * The native disposition card under a seeded check-back (#190/#191). Null
     * when no check-back is open; never fabricated from the bell alone.
     */
    val seedCard: SeedDispositionCard? = null,
    /**
     * A quiet line about the seed: "Opening when this reply finishes" while a
     * turn streams, or the failure notice when the seed could not be opened.
     * Never red, never a retry button.
     */
    val seedNotice: String? = null,
    /**
     * Set when the seed route answered 409: the check-back was resolved or
     * expired elsewhere. The host refreshes the bell and drops it, then clears
     * this through [ChatViewModel.acknowledgeSeedRejected].
     */
    val seedRejectedId: String? = null,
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

/**
 * The render state of one Planner block (ADR-0030).
 *
 * [Applied] belongs to the legacy `planner.dayPlan` chat card only: the server
 * no longer emits it, so a card restored from the persisted thread cannot prove
 * whether its blocks were already accepted. It renders read-only ("Already
 * applied") instead of offering a second Accept that would create a duplicate
 * slot. The live Planner screen is separate and unaffected.
 */
enum class PlanBlockState { Pending, Accepting, Accepted, Rejected, Applied }

/** The render state of one inline confirmation (ADR-0030). */
enum class ConfirmationState { Idle, Resolving, Handled, Failed }
