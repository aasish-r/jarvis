package com.jarvis.wellbeing.data.conversation

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import java.util.UUID
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlin.coroutines.cancellation.CancellationException

/**
 * Owns one chat session: the transcript, the composer draft, and the live
 * streamed reply. Survives configuration changes, so an in-flight turn keeps
 * streaming across rotation.
 */
class ChatViewModel(
    private val client: ConversationTurnSource,
    private val pendingSource: PendingSuggestionsSource? = client as? PendingSuggestionsSource,
    private val clock: () -> Long = System::currentTimeMillis,
) : ViewModel() {

    private val _state = MutableStateFlow(ChatUiState())
    val state: StateFlow<ChatUiState> = _state.asStateFlow()

    private var turnJob: Job? = null
    private var accumulator = ChunkAccumulator()

    init {
        refreshPending()
    }

    fun onDraftChange(value: String) {
        _state.update { it.copy(draft = value) }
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
            -> Unit // Rendered in #126; this slice streams text only.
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
                current.messages + ChatMessage(newId(), ChatMessage.Role.Assistant, text)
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
        fun factory(client: ConversationTurnSource): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return ChatViewModel(client) as T
                }
            }
    }
}
