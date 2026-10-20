package com.jarvis.wellbeing.ui.bell

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import com.jarvis.wellbeing.data.coaching.CoachingActionSource
import com.jarvis.wellbeing.data.coaching.CoachingCheckBack
import com.jarvis.wellbeing.data.coaching.CommitmentReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.DispositionRequest
import com.jarvis.wellbeing.data.coaching.DispositionRefType
import com.jarvis.wellbeing.data.coaching.DispositionResult
import com.jarvis.wellbeing.data.coaching.bellAgenda
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.data.conversation.PendingSuggestionsSource
import com.jarvis.wellbeing.data.conversation.badgeLabel
import java.time.LocalDate
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/**
 * The shell's single bell source (#190). Owns the pending read, the open state,
 * the per-card in-flight set and the coaching writes, so Chat, Today and More
 * share one badge and one agenda.
 *
 * State changes only after the server answers: a card leaves the list when the
 * store confirms, never optimistically. A failed write keeps the card and
 * raises one quiet [notice] line.
 */
class BellState(
    private val pending: PendingSuggestionsSource?,
    private val coaching: CoachingActionSource?,
    private val scope: CoroutineScope,
    private val today: () -> LocalDate = { LocalDate.now() },
) {
    var suggestions by mutableStateOf<List<PendingSuggestion>>(emptyList())
        private set

    /** True while the agenda sheet is over the current tab. */
    var open by mutableStateOf(false)
        private set

    /** Ids whose card is awaiting a server answer, so they dim. */
    var resolving by mutableStateOf<Set<String>>(emptySet())
        private set

    /** One quiet line for a failed write; never red and never a retry button. */
    var notice by mutableStateOf<String?>(null)
        private set

    var loading by mutableStateOf(false)
        private set

    /** Surface one quiet line (a failed write the shell observed); null clears it. */
    fun notify(message: String?) {
        notice = message
    }

    /** The ordered, expiry-filtered agenda the sheet renders. */
    val items: List<PendingSuggestion> get() = bellAgenda(suggestions, today())

    val badge: String? get() = badgeLabel(items.size)

    fun refresh() {
        if (loading) return
        scope.launch { read() }
    }

    /**
     * A caller that needs the agenda before it can act (a notification seed
     * arriving at cold start) awaits this read instead of racing [refresh].
     */
    suspend fun reload(): Boolean {
        if (loading) return false
        return read()
    }

    private suspend fun read(): Boolean {
        val source = pending ?: return false
        if (loading) return false
        loading = true
        return try {
            suggestions = source.loadPending()
            notice = null
            true
        } catch (_: Throwable) {
            // A failed read must not blank the agenda: keep the last snapshot.
            false
        } finally {
            loading = false
        }
    }

    fun openBell() {
        open = true
        refresh()
    }

    fun closeBell() {
        open = false
        notice = null
    }

    /** Approve a candidate/offer/ordinary suggestion; remove it after the ACK. */
    fun approve(id: String) = resolve(id) { source -> source.approve(id) }

    /** Dismiss a non-check-back suggestion; remove it after the ACK. */
    fun dismiss(id: String) = resolve(id) { source -> source.reject(id) }

    private fun resolve(id: String, action: suspend (PendingSuggestionsSource) -> Unit) {
        val source = pending ?: return
        if (id in resolving) return
        resolving = resolving + id
        scope.launch {
            try {
                action(source)
                suggestions = suggestions.filterNot { it.id == id }
                notice = null
            } catch (_: Throwable) {
                notice = "Couldn't update that card. It's still here."
            } finally {
                resolving = resolving - id
            }
        }
    }

    /**
     * "Not now" on a check-back: defer one day, no status and no reason. The
     * card returns to the agenda when the server's next read decides it may.
     */
    fun notNow(suggestion: PendingSuggestion) {
        val checkBack = CoachingCheckBack.from(suggestion)
        if (checkBack == null) {
            dismiss(suggestion.id)
            return
        }
        val source = coaching ?: return
        if (suggestion.id in resolving) return
        resolving = resolving + suggestion.id
        scope.launch {
            try {
                source.skipCheckBack(suggestion.id)
                suggestions = suggestions.filterNot { it.id == suggestion.id }
                notice = null
            } catch (_: Throwable) {
                notice = "Couldn't put that aside. It's still here."
            } finally {
                resolving = resolving - suggestion.id
            }
        }
    }

    /**
     * Write a disposition from a bell card. Returns the server's result so the
     * caller can show the reason's next step; null means nothing was written.
     */
    suspend fun dispose(
        suggestion: PendingSuggestion,
        outcome: DispositionOutcome,
        reason: CommitmentReason? = null,
        note: String? = null,
    ): Result<DispositionResult>? {
        val checkBack = CoachingCheckBack.from(suggestion) ?: return null
        val source = coaching ?: return null
        if (outcome.requiresReason && reason == null) return null
        if (outcome !in checkBack.outcomes) return null
        resolving = resolving + suggestion.id
        return try {
            val result = source.dispose(
                DispositionRequest.forItem(
                    refType = DispositionRefType.Commitment,
                    refId = checkBack.commitmentId,
                    outcome = outcome,
                    reason = reason,
                    note = note,
                ),
            )
            // The server ACKed: the commitment this card asked about is resolved,
            // so the card leaves now rather than after a second round-trip.
            suggestions = suggestions.filterNot { it.id == suggestion.id }
            Result.success(result)
        } catch (t: Throwable) {
            Result.failure(t)
        } finally {
            resolving = resolving - suggestion.id
            // Re-read so the rest of the agenda is the server's, not ours.
            refresh()
        }
    }

    /**
     * A 409 on the seed route means the card was resolved or expired elsewhere:
     * drop it now and let the next read replace the agenda.
     */
    fun drop(suggestionId: String) {
        suggestions = suggestions.filterNot { it.id == suggestionId }
        refresh()
    }
}

/** One shell-level bell for the whole app. */
@Composable
fun rememberBellState(
    pending: PendingSuggestionsSource?,
    coaching: CoachingActionSource?,
    today: () -> LocalDate = { LocalDate.now() },
): BellState {
    val scope = rememberCoroutineScope()
    val state = remember(pending, coaching) {
        BellState(pending = pending, coaching = coaching, scope = scope, today = today)
    }
    return state
}
