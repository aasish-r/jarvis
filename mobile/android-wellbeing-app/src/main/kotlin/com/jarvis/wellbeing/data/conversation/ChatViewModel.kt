package com.jarvis.wellbeing.data.conversation

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.jarvis.wellbeing.TodaySchedule
import java.time.OffsetDateTime
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlin.coroutines.cancellation.CancellationException

/** Supplies today's planner data for the opening witness block (mockup A1/B1). */
fun interface DaySource {
    /** Today's slots split into the Now / Upcoming / Tasks view, or null. */
    suspend fun loadDay(): TodaySchedule.Today?
}

/**
 * Owns one chat session: the transcript, the composer draft, and the live
 * streamed reply. Survives configuration changes, so an in-flight turn keeps
 * streaming across rotation.
 */
class ChatViewModel(
    private val client: ConversationTurnSource,
    private val pendingSource: PendingSuggestionsSource? = client as? PendingSuggestionsSource,
    private val threadSource: ConversationThreadSource? = client as? ConversationThreadSource,
    private val daySource: DaySource? = null,
    private val clock: () -> Long = System::currentTimeMillis,
    private val now: () -> OffsetDateTime = { OffsetDateTime.now(ZoneId.systemDefault()) },
    private val displayName: String? = null,
) : ViewModel() {

    private val _state = MutableStateFlow(
        ChatUiState(prompts = TranscriptFormat.promptsFor(now())),
    )
    val state: StateFlow<ChatUiState> = _state.asStateFlow()

    private var turnJob: Job? = null
    private var accumulator = ChunkAccumulator()

    init {
        refreshPending()
        loadThread()
        loadOpening()
    }

    fun onDraftChange(value: String) {
        _state.update { it.copy(draft = value) }
    }

    /**
     * Load the persisted transcript (mockup A1): the thread returns messages
     * with their recorded actions, so undo chips survive a reload.
     */
    fun loadThread() {
        val source = threadSource ?: return
        viewModelScope.launch {
            try {
                val messages = source.loadThread()
                _state.update { it.copy(messages = messages) }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Throwable) {
                // A failed read must not blank the chat or shout at an unpaired
                // device: the transcript simply stays as it was (witness framing).
            }
        }
    }

    /** Build the opening witness block from today's data (mockup A1/B1). */
    fun loadOpening() {
        val source = daySource ?: return
        viewModelScope.launch {
            try {
                val day = source.loadDay()
                _state.update {
                    it.copy(
                        opening = day?.let { d ->
                            TranscriptFormat.openingWitness(d, now(), displayName)
                        },
                    )
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Throwable) {
                // No day to witness: keep the greeting-only empty state (B1).
            }
        }
    }

    /** Refresh the bell count from the pending store (mockup C3). */
    fun refreshPending() {
        val source = pendingSource ?: return
        viewModelScope.launch {
            try {
                val pending = source.loadPending()
                _state.update { it.copy(pendingSuggestions = pending) }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                // A failed feed must not blank the chat: keep whatever we had.
                _state.update { it.copy(error = t.message ?: "Couldn't load suggestions") }
            }
        }
    }

    fun openBell() {
        _state.update { it.copy(bellOpen = true) }
        refreshPending()
    }

    fun closeBell() {
        _state.update { it.copy(bellOpen = false) }
    }

    /** Approve a suggestion; the card leaves the list once the store confirms. */
    fun approveSuggestion(id: String) = resolveSuggestion(id, approve = true)

    /** Dismiss a suggestion without applying it. */
    fun dismissSuggestion(id: String) = resolveSuggestion(id, approve = false)

    private fun resolveSuggestion(id: String, approve: Boolean) {
        val source = pendingSource ?: return
        if (id in _state.value.resolving) return
        _state.update { it.copy(resolving = it.resolving + id) }
        viewModelScope.launch {
            try {
                if (approve) source.approve(id) else source.reject(id)
                _state.update { current ->
                    current.copy(
                        pendingSuggestions = current.pendingSuggestions.filterNot { it.id == id },
                        resolving = current.resolving - id,
                    )
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        resolving = it.resolving - id,
                        error = t.message ?: "Couldn't update that suggestion",
                    )
                }
            }
        }
    }

    /**
     * Undo an applied action (mockup A1/B3), then reload the thread so the
     * "Undone — …" marker and the refreshed chip state appear.
     */
    fun undoAction(actionId: String) {
        val source = threadSource ?: return
        if (_state.value.undoingActionId != null) return
        _state.update { it.copy(undoingActionId = actionId, error = null) }
        viewModelScope.launch {
            try {
                source.undo(actionId)
                _state.update { current ->
                    current.copy(
                        undoingActionId = null,
                        messages = current.messages.map { message ->
                            message.copy(
                                actions = message.actions.map { action ->
                                    if (action.id == actionId) {
                                        action.copy(status = "undone", undoable = false)
                                    } else {
                                        action
                                    }
                                },
                            )
                        },
                    )
                }
                loadThread()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        undoingActionId = null,
                        error = t.message ?: "Couldn't undo that action",
                    )
                }
            }
        }
    }

    /** Send the current draft (mockup A1/B2: send flips to stop while streaming). */
    fun send() {
        val draft = _state.value.draft
        if (draft.isBlank() || _state.value.isStreaming) return
        _state.update {
            it.copy(
                messages = it.messages + ChatMessage(newId(), ChatMessage.Role.User, draft.trim()),
                draft = "",
                streamingText = "",
                thinking = true,
                isStreaming = true,
                error = null,
                retryMessage = null,
            )
        }
        runTurn(draft.trim())
    }

    /** Send a quick-action prompt chip as a message (mockup C2). */
    fun sendPrompt(prompt: String) {
        if (_state.value.isStreaming) return
        _state.update { it.copy(draft = prompt) }
        send()
    }

    /** Retry after a recoverable failure, resending the preserved message. */
    fun retry() {
        val message = _state.value.retryMessage ?: return
        if (_state.value.isStreaming) return
        _state.update {
            it.copy(
                streamingText = "",
                thinking = true,
                isStreaming = true,
                error = null,
                retryMessage = null,
            )
        }
        runTurn(message)
    }

    /** Stop the in-flight turn, keeping whatever text already arrived. */
    fun stop() {
        turnJob?.cancel()
        turnJob = null
        finishStream()
    }

    private fun runTurn(message: String) {
        turnJob = viewModelScope.launch {
            accumulator = ChunkAccumulator()
            try {
                client.streamTurn(message) { event ->
                    // Called inline from the stream read; keep state updates
                    // synchronous so batches land in arrival order.
                    handleEvent(event)
                }
                finishStream()
                // Actions live on the persisted message, not the stream: reload
                // the thread so this turn's undo chips appear (mockup A1/B3).
                loadThread()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        isStreaming = false,
                        thinking = false,
                        streamingText = null,
                        error = t.message ?: "Something went wrong",
                        retryMessage = message,
                    )
                }
            }
        }
    }

    private fun handleEvent(event: ConversationEvent) {
        when (event) {
            is ConversationEvent.Thinking -> _state.update { it.copy(thinking = true) }
            is ConversationEvent.Token -> {
                val batch = accumulator.append(event.text, clock())
                if (batch != null) {
                    _state.update { it.copy(thinking = false, streamingText = accumulator.text) }
                } else {
                    _state.update { it.copy(thinking = false) }
                }
            }
            is ConversationEvent.Reset -> {
                accumulator.clear()
                _state.update { it.copy(streamingText = "") }
            }
            is ConversationEvent.View,
            is ConversationEvent.Confirmation,
            is ConversationEvent.DataChanged,
            -> Unit // View Components render in a later slice (#126 follow-up).
            is ConversationEvent.Done -> _state.update { it.copy(thinking = false) }
            is ConversationEvent.Error -> _state.update {
                it.copy(error = event.message, retryMessage = null)
            }
        }
    }

    /** Commit the streamed reply into the transcript and return to idle. */
    private fun finishStream() {
        // Release any sub-window remainder so the final batch is not lost.
        accumulator.flush(clock())
        val text = accumulator.text
        _state.update { current ->
            val messages = if (text.isNotEmpty()) {
                current.messages + ChatMessage(
                    id = newId(),
                    role = ChatMessage.Role.Assistant,
                    text = text,
                    createdAt = now(),
                )
            } else {
                current.messages
            }
            current.copy(
                messages = messages,
                streamingText = null,
                thinking = false,
                isStreaming = false,
                retryMessage = null,
            )
        }
    }

    private fun newId(): String = UUID.randomUUID().toString()

    companion object {
        /**
         * Build a factory that wires a [ConversationClient] from the paired
         * device token, read exactly like `TodayApi.java` does.
         */
        fun factory(
            client: ConversationTurnSource,
            daySource: DaySource? = null,
            displayName: String? = null,
        ): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return ChatViewModel(
                        client = client,
                        daySource = daySource,
                        displayName = displayName,
                    ) as T
                }
            }
    }
}
