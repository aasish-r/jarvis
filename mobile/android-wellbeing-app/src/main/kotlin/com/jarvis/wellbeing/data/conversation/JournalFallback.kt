package com.jarvis.wellbeing.data.conversation

import java.time.LocalDate

/**
 * The no-loss fallback for a Conversation turn that matched no Capability
 * (ADR-0004, #138).
 *
 * The Conversation deliberately bypasses the extraction pipeline, so a turn the
 * Assistant could not turn into an action used to have nowhere to land — the
 * biggest data-loss risk in retiring Telegram. When a turn applies no Capability
 * we preserve the user's text here and offer to save it as a journal entry, the
 * same catch-all role the journal plays on the extraction path.
 *
 * [message] is the exact user text, so accepting writes a real record; the entry
 * is dated [date] (the user's local day the turn was sent).
 */
data class JournalFallback(
    val message: String,
    val date: LocalDate,
    val state: State = State.Offered,
) {
    /** Lifecycle of the offered capture. */
    enum class State {
        /** Offered to the user; awaiting accept or dismiss. */
        Offered,

        /** The save is in flight. */
        Saving,

        /** The record was written; the offer collapses to a quiet confirmation. */
        Saved,

        /** The user waved it away. Quiet — the offer leaves the composer area. */
        Dismissed,

        /** The write failed; the text is still preserved and can be retried. */
        Failed,
    }

    /** Whether the offer still needs the user's attention. */
    val isOpen: Boolean get() = state == State.Offered || state == State.Saving || state == State.Failed

    /** Whether the card still occupies the composer area (a save stays visible). */
    val isVisible: Boolean get() = state != State.Dismissed

    /** Whether a retry affordance applies (the save failed). */
    val canRetry: Boolean get() = state == State.Failed

    /** The offer's prompt, kept here so the decision is testable off-Compose. */
    val prompt: String
        get() = when (state) {
            State.Saved -> "Saved to your journal."
            State.Saving -> "Saving to your journal…"
            State.Failed -> "Couldn't save that — try again?"
            State.Offered, State.Dismissed -> "No action taken. Save this to your journal?"
        }
}

/**
 * Whether a completed turn should offer the journal fallback.
 *
 * A turn is "no Capability" when the Assistant neither applied an action nor
 * rendered a View Component (which includes the staged-destructive
 * confirmation, itself a View). Errors and blank turns never reach here.
 *
 * Pure so the policy is unit-testable without Compose. [hadAction] is known only
 * after the post-turn thread reload, because recorded actions live on the
 * persisted message rather than the SSE stream.
 */
fun shouldOfferJournalFallback(
    message: String,
    hadAction: Boolean,
    hadView: Boolean,
): Boolean = message.isNotBlank() && !hadAction && !hadView
