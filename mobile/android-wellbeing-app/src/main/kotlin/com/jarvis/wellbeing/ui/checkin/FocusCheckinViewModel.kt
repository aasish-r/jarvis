package com.jarvis.wellbeing.ui.checkin

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** One frame of the focus check-in (mockup C1). */
data class FocusCheckinUiState(
    val loading: Boolean = true,
    val slot: FocusCheckin.Slot? = null,
    val mood: FocusCheckin.Mood = FocusCheckin.defaultMood,
    val submitting: Boolean = false,
    val done: Boolean = false,
    val error: String? = null,
) {
    /** True once the block has loaded and no submit is in flight. */
    val canAct: Boolean get() = !loading && !submitting && slot != null
}

/**
 * Drives the focus check-in from a [FocusCheckinApi]. Owns the mood selection
 * and the start/snooze actions; closing the screen is the caller's job once
 * [FocusCheckinUiState.done] flips true.
 */
class FocusCheckinViewModel(
    private val slotId: String,
    private val api: FocusCheckinApi,
) : ViewModel() {

    private val _state = MutableStateFlow(FocusCheckinUiState())
    val state: StateFlow<FocusCheckinUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            try {
                val slot = api.loadSlot(slotId)
                _state.update { it.copy(loading = false, slot = slot) }
            } catch (t: Throwable) {
                _state.update {
                    it.copy(loading = false, error = t.message ?: "Couldn't load this check-in")
                }
            }
        }
    }

    fun selectMood(mood: FocusCheckin.Mood) {
        _state.update { it.copy(mood = mood) }
    }

    /** Start focus: post the answer as a Conversation turn, then close. */
    fun startFocus() {
        val current = _state.value
        val slot = current.slot ?: return
        if (!current.canAct) return
        _state.update { it.copy(submitting = true, error = null) }
        viewModelScope.launch {
            try {
                api.postTurn(FocusCheckin.startTurnText(slot, current.mood))
                _state.update { it.copy(submitting = false, done = true) }
            } catch (t: Throwable) {
                _state.update {
                    it.copy(submitting = false, error = t.message ?: "Couldn't start focus")
                }
            }
        }
    }

    /** Snooze 10 min: nudge the server reminder and post a turn, then close. */
    fun snooze() {
        val current = _state.value
        val slot = current.slot ?: return
        if (!current.canAct) return
        _state.update { it.copy(submitting = true, error = null) }
        viewModelScope.launch {
            try {
                api.snooze(slot.id)
                api.postTurn(FocusCheckin.snoozeTurnText(slot))
                _state.update { it.copy(submitting = false, done = true) }
            } catch (t: Throwable) {
                _state.update {
                    it.copy(submitting = false, error = t.message ?: "Couldn't snooze")
                }
            }
        }
    }

    /** Dismiss without acting: safe to close, no turn posted. */
    fun dismiss() {
        _state.update { it.copy(done = true) }
    }

    companion object {
        fun factory(slotId: String, api: FocusCheckinApi): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T =
                    FocusCheckinViewModel(slotId, api) as T
            }
    }
}
