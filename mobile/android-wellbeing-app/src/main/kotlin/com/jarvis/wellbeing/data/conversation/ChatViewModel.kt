package com.jarvis.wellbeing.data.conversation

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.cache.ConnectivityMonitor
import com.jarvis.wellbeing.data.coaching.CoachingActionSource
import com.jarvis.wellbeing.data.coaching.CoachingSeedRequest
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.DispositionPhase
import com.jarvis.wellbeing.data.coaching.DispositionRefType
import com.jarvis.wellbeing.data.coaching.ResolveRequest
import com.jarvis.wellbeing.data.coaching.SeedDispositionCard
import com.jarvis.wellbeing.data.coaching.seedCardFor
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import org.json.JSONObject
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
    private val actionsSource: ConversationActionsSource? = client as? ConversationActionsSource,
    private val journalSource: JournalCaptureSource? = client as? JournalCaptureSource,
    private val daySource: DaySource? = null,
    private val clock: () -> Long = System::currentTimeMillis,
    private val now: () -> OffsetDateTime = { OffsetDateTime.now(ZoneId.systemDefault()) },
    private val today: () -> LocalDate = { LocalDate.now(ZoneId.systemDefault()) },
    private val displayName: String? = null,
    /**
     * Read-only offline cache signal (ADR-0031). When present, the ViewModel
     * gates sending on connectivity and re-fetches on reconnect. Null keeps the
     * original always-online behaviour for tests and hosts without the monitor.
     */
    private val connectivity: ConnectivityMonitor? = null,
    /**
     * The seeded-check-back route (#190). Defaults to the turn client when it
     * implements it, so a host that passes a [ConversationClient] needs no extra
     * wiring.
     */
    private val seedSource: CoachingSeedSource? = client as? CoachingSeedSource,
    /** The resolve write behind the native card (#191). Null = card read-only. */
    private val coachingSource: CoachingActionSource? = null,
) : ViewModel() {

    private val _state = MutableStateFlow(
        ChatUiState(prompts = TranscriptFormat.promptsFor(now())),
    )
    val state: StateFlow<ChatUiState> = _state.asStateFlow()

    private var turnJob: Job? = null
    private var accumulator = ChunkAccumulator()

    /**
     * Per-turn bookkeeping for the no-loss journal fallback (#138): the user
     * text of the turn in flight, and whether it rendered a View Component
     * (which includes a staged confirmation). A turn that ends with neither a
     * View nor a recorded action is preserved as an offer to journal it.
     */
    private var turnMessage: String = ""
    private var turnHadView: Boolean = false

    /**
     * Seed bookkeeping (#190): the check-back currently being opened, the one
     * held while a turn streams (at most one), and the last one opened so a
     * re-tap is a no-op rather than a second question. That guard is only a
     * same-process shortcut: the server is the authority and is idempotent per
     * staged check-back, so opening the card again after process death returns
     * the message already in the thread instead of appending a second copy.
     */
    private var activeSeedId: String? = null
    private var heldSeed: CoachingSeedRequest? = null
    private var lastSeededId: String? = null
    private var seedJob: Job? = null

    init {
        refreshPending()
        loadThread()
        loadOpening()
        observeConnectivity()
    }

    /**
     * Track connectivity (ADR-0031): reflect the offline flag in the UI, and on
     * a reconnect refresh the cache from the network so a device that left
     * airplane mode sees current data without a manual pull.
     */
    private fun observeConnectivity() {
        val monitor = connectivity ?: return
        _state.update { it.copy(offline = !monitor.isOnline()) }
        viewModelScope.launch {
            var wasOffline = !monitor.isOnline()
            monitor.onlineFlow().distinctUntilChanged().collect { online ->
                _state.update { it.copy(offline = !online) }
                if (online && wasOffline) {
                    // Reconnected: revalidate the cached slices.
                    loadThread()
                    refreshPending()
                    loadOpening()
                }
                wasOffline = !online
            }
        }
    }

    /** True from send until the stream finishes or is stopped. */
    private var lastSentAttachment: PendingAttachment? = null

    fun onDraftChange(value: String) {
        _state.update { it.copy(draft = value) }
    }

    /**
     * Record a picked photo (#137). A selected attachment joins the draft on the
     * next send; it is never auto-sent, so the user still confirms with send.
     */
    fun onAttachmentPicked(attachment: PendingAttachment) {
        _state.update { it.copy(attachment = AttachmentSlot.Selected(attachment), error = null) }
    }

    /** Clear the composer's pending attachment without sending it (#137). */
    fun onAttachmentCleared() {
        _state.update { it.copy(attachment = AttachmentSlot.Empty) }
    }

    /** Keep a picked photo after a downscale failure so the user can retry (#137). */
    fun onAttachmentFailed(attachment: PendingAttachment, message: String) {
        _state.update { it.copy(attachment = AttachmentSlot.Failed(attachment, message)) }
    }

    /**
     * Load the persisted transcript (mockup A1): the thread returns messages
     * with their recorded actions, so undo chips survive a reload.
     *
     * A `planner.dayPlan` card found here is a legacy artifact — the server no
     * longer emits that component. Its per-block accept state was never
     * persisted, so after process death it cannot be known whether a block was
     * already applied. Seed [PlanBlockState.Applied] so the card renders
     * read-only instead of offering an Accept that would create a second slot.
     */
    fun loadThread() {
        val source = threadSource ?: return
        viewModelScope.launch {
            try {
                val messages = source.loadThread()
                _state.update {
                    it.copy(
                        messages = messages,
                        // An explicit in-process state (accepted/rejected) wins
                        // over the restored default.
                        planBlocks = restoredPlanBlocks(messages) + it.planBlocks,
                    )
                }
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
     * Open one coaching check-back (#190). The bell has already moved the shell
     * to Chat; Chat asks the server for the coach's question on first show.
     *
     * - Re-tapping the same card in this process is a no-op. The server is the
     *   authority: the seed route is idempotent per staged check-back, so a
     *   re-tap after process death returns the existing message too.
     * - While a turn streams, at most one seed is held and the UI says
     *   "Opening when this reply finishes". The turn is never cancelled.
     * - A failure keeps the card in the bell and shows a quiet line here; a 409
     *   means it was resolved elsewhere, so the shell refreshes the bell.
     */
    fun requestSeed(seed: CoachingSeedRequest) {
        val id = seed.suggestionId
        if (id.isBlank()) return
        if (id == activeSeedId || id == lastSeededId) return
        if (_state.value.isStreaming || seedJob?.isActive == true) {
            heldSeed = seed
            _state.update { it.copy(seedNotice = "Opening when this reply finishes") }
            return
        }
        startSeed(seed)
    }

    private fun startSeed(seed: CoachingSeedRequest) {
        val source = seedSource
        if (source == null) {
            _state.update {
                it.copy(seedNotice = "Opening a check-back isn't available in this build.")
            }
            return
        }
        activeSeedId = seed.suggestionId
        _state.update { it.copy(seedNotice = null) }
        seedJob = viewModelScope.launch {
            try {
                if (seed.opensSuggestion) {
                    // A Money item seeds its own Pane server-side; the thread
                    // reload below is what shows it (#536).
                    source.openSuggestion(seed.suggestionId)
                    _state.update { it.copy(seedCard = null, seedNotice = null) }
                    lastSeededId = seed.suggestionId
                    loadThread()
                    return@launch
                }
                val payload = source.seedCheckBack(seed.suggestionId)
                val card = seedCardFor(seed.checkBack, payload.message, today())
                _state.update { current ->
                    // The persisted message comes from the server; append it so a
                    // reload race never loses the question, and never compose one.
                    val messages = if (current.messages.any { it.id == payload.messageId }) {
                        current.messages
                    } else {
                        current.messages + ChatMessage(
                            id = payload.messageId ?: newId(),
                            role = ChatMessage.Role.Assistant,
                            text = payload.message,
                            createdAt = now(),
                        )
                    }
                    current.copy(messages = messages, seedCard = card, seedNotice = null)
                }
                lastSeededId = seed.suggestionId
                loadThread()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (conflict: ConversationConflictException) {
                // Resolved or expired elsewhere: keep the bell honest and drop the
                // card; the shell refreshes the agenda and clears this flag.
                _state.update {
                    it.copy(
                        seedRejectedId = seed.suggestionId,
                        seedCard = null,
                        seedNotice = null,
                    )
                }
            } catch (_: Throwable) {
                _state.update {
                    it.copy(
                        seedNotice = if (seed.opensSuggestion) {
                            "Couldn't open that. It's still in the bell."
                        } else {
                            "Couldn't open that check-back. It's still in the bell."
                        },
                    )
                }
            } finally {
                activeSeedId = null
                seedJob = null
                resumeHeldSeed()
            }
        }
    }

    /** Open the one seed held during streaming, now that the reply finished. */
    private fun resumeHeldSeed() {
        if (seedJob?.isActive == true) return
        if (_state.value.isStreaming) return
        val next = heldSeed ?: return
        heldSeed = null
        startSeed(next)
    }

    /**
     * Resolve the seeded check-back: `Done` is one tap, or the optional-reason
     * sheet saves `Dropped` (with no reason when none is picked). The resolved
     * line is rendered from the item the server returns, never a local guess.
     */
    fun resolveSeed(
        outcome: DispositionOutcome,
        reason: DispositionReason? = null,
    ) {
        val source = coachingSource ?: return
        val card = _state.value.seedCard ?: return
        if (card.phase == DispositionPhase.Saving) return
        if (outcome !in card.outcomes) return
        val taskId = card.taskId ?: return
        _state.update { it.copy(seedCard = card.saving(outcome, reason), seedNotice = null) }
        viewModelScope.launch {
            try {
                val result = source.resolve(
                    ResolveRequest(
                        refType = DispositionRefType.Task,
                        refId = taskId,
                        outcome = outcome,
                        reason = reason,
                    ),
                )
                _state.update { current ->
                    val active = current.seedCard ?: return@update current
                    // The server's next step wins; the local reason copy is only a
                    // fallback when the server sent none.
                    val nextStep = result.nextStep.ifBlank {
                        reason?.nextStep.orEmpty()
                    }
                    current.copy(seedCard = active.saved(result.item, nextStep), seedNotice = null)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Throwable) {
                _state.update { current ->
                    val active = current.seedCard ?: return@update current
                    current.copy(
                        seedCard = active.failed(
                            "Couldn't save that. Your card is still here.",
                        ),
                    )
                }
            }
        }
    }

    /** "Later": drop the next-step line and the card; nothing else changes. */
    fun dismissSeedCard() {
        _state.update { it.copy(seedCard = null, seedNotice = null) }
    }

    /** "Talk it through": the conversation is already open; keep the card quiet. */
    fun talkItThroughSeed() {
        _state.update { current ->
            val card = current.seedCard ?: return@update current
            current.copy(seedCard = card.copy(nextStep = null))
        }
    }

    /** The shell has refreshed the bell after a 409; stop asking this turn. */
    fun acknowledgeSeedRejected() {
        _state.update { it.copy(seedRejectedId = null) }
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
        if (_state.value.offline) return
        val draft = _state.value.draft
        val selected = (_state.value.attachment as? AttachmentSlot.Selected)?.attachment
        if ((draft.isBlank() && selected == null) || _state.value.isStreaming) return
        val text = draft.trim().ifEmpty { ATTACHMENT_ONLY_MESSAGE }
        _state.update {
            it.copy(
                messages = it.messages + ChatMessage(
                    newId(),
                    ChatMessage.Role.User,
                    text,
                    attachment = selected,
                ),
                draft = "",
                attachment = AttachmentSlot.Empty,
                streamingText = "",
                thinking = true,
                isStreaming = true,
                error = null,
                retryMessage = null,
            )
        }
        runTurn(text, selected)
    }

    /** Send a quick-action prompt chip as a message (mockup C2). */
    fun sendPrompt(prompt: String) {
        if (_state.value.isStreaming || _state.value.offline) return
        _state.update { it.copy(draft = prompt) }
        send()
    }

    /**
     * Retry after a recoverable failure, resending the preserved message and its
     * attachment (#137). A failed retry keeps them so the user can try again.
     */
    fun retry() {
        val draft = _state.value.draft
        // Prefer the attachment from the failed turn; otherwise any photo picked
        // since the failure joins the retry (#137).
        val attachment = _state.value.retryAttachment
            ?: (_state.value.attachment as? AttachmentSlot.Selected)?.attachment
        val text = _state.value.retryMessage
            ?: draft.trim().takeIf { it.isNotEmpty() }
            ?: return
        if (_state.value.isStreaming) return
        _state.update {
            it.copy(
                streamingText = "",
                thinking = true,
                isStreaming = true,
                error = null,
                retryMessage = null,
                retryAttachment = null,
                attachment = if (attachment != null) {
                    AttachmentSlot.Selected(attachment)
                } else {
                    it.attachment
                },
            )
        }
        runTurn(text, attachment)
    }

    /** Stop the in-flight turn, keeping whatever text already arrived. */
    fun stop() {
        turnJob?.cancel()
        turnJob = null
        finishStream()
    }

    private fun runTurn(message: String, attachment: PendingAttachment? = null) {
        turnJob = viewModelScope.launch {
            accumulator = ChunkAccumulator()
            turnMessage = message
            turnHadView = false
            try {
                client.streamTurn(message, attachment) { event ->
                    // Called inline from the stream read; keep state updates
                    // synchronous so batches land in arrival order.
                    handleEvent(event)
                }
                finishStream()
                // Actions live on the persisted message, not the stream: reload
                // the thread so this turn's undo chips appear (mockup A1/B3).
                loadThread()
                // With the thread reloaded, decide whether this turn needs the
                // no-loss journal fallback (#138).
                offerJournalFallbackIfNeeded()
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
                        retryAttachment = attachment,
                        // Keep the picked photo visible so a retry has it, unless
                        // the failed turn was text-only.
                        attachment = if (attachment != null) {
                            AttachmentSlot.Selected(attachment)
                        } else {
                            it.attachment
                        },
                    )
                }
                resumeHeldSeed()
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
            is ConversationEvent.View -> {
                turnHadView = true
                _state.update {
                    it.copy(streamingViews = it.streamingViews + event.component)
                }
            }
            is ConversationEvent.Confirmation -> {
                turnHadView = true
                _state.update {
                    val id = event.pendingActionId.ifEmpty {
                        ConfirmationPayload.from(event.component.params).pendingActionId
                    }
                    // A confirmation is also a card; append it so it renders with
                    // the reply, and record its resolving state by pending id.
                    it.copy(
                        streamingViews = it.streamingViews + event.component,
                        confirmations = if (id.isEmpty()) {
                            it.confirmations
                        } else {
                            it.confirmations + (id to ConfirmationState.Idle)
                        },
                    )
                }
            }
            is ConversationEvent.DataChanged -> Unit // No cache to invalidate yet.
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
            val views = current.streamingViews
            val hasReply = text.isNotEmpty() || views.isNotEmpty()
            val messages = if (hasReply) {
                current.messages + ChatMessage(
                    id = newId(),
                    role = ChatMessage.Role.Assistant,
                    text = text,
                    viewComponents = views,
                    createdAt = now(),
                )
            } else {
                current.messages
            }
            current.copy(
                messages = messages,
                streamingText = null,
                streamingViews = emptyList(),
                thinking = false,
                isStreaming = false,
                retryMessage = null,
            )
        }
        // A check-back requested mid-turn waited for exactly this moment.
        resumeHeldSeed()
    }

    /**
     * Offer the no-loss journal fallback when this turn applied no Capability
     * (#138). Called after the post-turn thread reload, so any recorded action is
     * visible: if the turn rendered no View and its assistant reply carries no
     * action, the user's text would otherwise be silently dropped — so it is
     * preserved as an offer to save it to the journal.
     *
     * A turn already handled by a fallback (Saved/Dismissed) is left alone, and
     * a new turn replaces a stale offer.
     */
    private fun offerJournalFallbackIfNeeded() {
        val state = _state.value
        if (state.journalFallback?.state == JournalFallback.State.Saving) return
        val hadAction = state.messages.lastOrNull()
            ?.takeIf { it.role == ChatMessage.Role.Assistant }
            ?.actions
            ?.isNotEmpty() == true
        if (!shouldOfferJournalFallback(turnMessage, hadAction, turnHadView)) {
            // Actionable turn: clear any offer from a previous turn.
            _state.update { it.copy(journalFallback = null) }
            return
        }
        _state.update {
            it.copy(
                journalFallback = JournalFallback(
                    message = turnMessage,
                    date = today(),
                ),
            )
        }
    }

    /** Accept the offered capture: write the preserved text as a journal entry. */
    fun acceptJournalFallback() {
        val fallback = _state.value.journalFallback ?: return
        if (fallback.state == JournalFallback.State.Saving) return
        val source = journalSource
        if (source == null) {
            _state.update {
                it.copy(
                    journalFallback = fallback.copy(state = JournalFallback.State.Failed),
                    error = "Saving to your journal isn't available on this device",
                )
            }
            return
        }
        _state.update {
            it.copy(journalFallback = fallback.copy(state = JournalFallback.State.Saving))
        }
        viewModelScope.launch {
            try {
                source.saveJournalEntry(fallback.date, fallback.message)
                _state.update { current ->
                    val offered = current.journalFallback ?: fallback
                    current.copy(journalFallback = offered.copy(state = JournalFallback.State.Saved))
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update { current ->
                    val offered = current.journalFallback ?: fallback
                    current.copy(
                        journalFallback = offered.copy(state = JournalFallback.State.Failed),
                        error = t.message ?: "Couldn't save to your journal",
                    )
                }
            }
        }
    }

    /**
     * Dismiss the offered capture. Quiet: the offer leaves the composer area and
     * nothing is written. The user's message stays in the transcript, so no turn
     * is silently dropped even then.
     */
    fun dismissJournalFallback() {
        val fallback = _state.value.journalFallback ?: return
        if (fallback.state == JournalFallback.State.Saving) return
        _state.update {
            it.copy(journalFallback = fallback.copy(state = JournalFallback.State.Dismissed))
        }
    }

    /**
     * Complete a task-list row (ADR-0030). The write goes through the owning
     * component's `complete` action, so the same trust spine that guards the web
     * decides whether it applies or stages a confirmation.
     */
    fun completeTask(componentId: String, taskId: String) {
        val source = actionsSource ?: return
        if (_state.value.taskRow(taskId) == TaskRowState.Completing) return
        _state.update { it.copy(taskRows = it.taskRows + (taskId to TaskRowState.Completing)) }
        viewModelScope.launch {
            try {
                val outcome = source.invokeViewAction(
                    componentId = componentId,
                    actionId = "complete",
                    params = JSONObject().put("task_id", taskId),
                )
                applyActionOutcome(outcome, taskId)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        taskRows = it.taskRows + (taskId to TaskRowState.Failed),
                        error = t.message ?: "Couldn't complete that task",
                    )
                }
            }
        }
    }

    /**
     * Accept a proposed planner block (ADR-0030): create the slot through the
     * Planner component's `create_slot` action, then mark the block accepted.
     * Rejecting a block is a local decision (the server logs feedback only), so
     * [rejectPlanBlock] needs no network.
     *
     * Only a block this process still holds as [PlanBlockState.Pending] may be
     * accepted. A legacy `planner.dayPlan` card restored from the persisted
     * thread is [PlanBlockState.Applied] (read-only): its accept state cannot be
     * proven, so a re-tap must never write a second slot.
     */
    fun acceptPlanBlock(componentId: String, messageId: String, index: Int, params: JSONObject) {
        val source = actionsSource ?: return
        val key = planKey(messageId, index)
        if (_state.value.planBlock(key) != PlanBlockState.Pending) return
        _state.update { it.copy(planBlocks = it.planBlocks + (key to PlanBlockState.Accepting)) }
        viewModelScope.launch {
            try {
                val outcome = source.invokeViewAction(
                    componentId = componentId,
                    actionId = "create_slot",
                    params = params,
                )
                if (outcome.needsConfirmation) {
                    applyActionOutcome(outcome, null)
                    _state.update { it.copy(planBlocks = it.planBlocks + (key to PlanBlockState.Pending)) }
                } else {
                    _state.update { it.copy(planBlocks = it.planBlocks + (key to PlanBlockState.Accepted)) }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        planBlocks = it.planBlocks + (key to PlanBlockState.Pending),
                        error = t.message ?: "Couldn't accept that block",
                    )
                }
            }
        }
    }

    /** Reject a proposed planner block locally; nothing is written server-side. */
    fun rejectPlanBlock(messageId: String, index: Int) {
        val key = planKey(messageId, index)
        // A restored legacy card is read-only, so it cannot be re-decided either.
        if (_state.value.planBlock(key) != PlanBlockState.Pending) return
        _state.update { it.copy(planBlocks = it.planBlocks + (key to PlanBlockState.Rejected)) }
    }

    /** Approve a staged confirmation inline (mockup B4). */
    fun approveConfirmation(pendingActionId: String) =
        resolveConfirmation(pendingActionId, approve = true)

    /** Cancel a staged confirmation without applying it (mockup B4). */
    fun rejectConfirmation(pendingActionId: String) =
        resolveConfirmation(pendingActionId, approve = false)

    private fun resolveConfirmation(pendingActionId: String, approve: Boolean) {
        val source = actionsSource ?: return
        if (pendingActionId.isEmpty()) return
        if (_state.value.confirmation(pendingActionId) == ConfirmationState.Resolving) return
        _state.update {
            it.copy(confirmations = it.confirmations + (pendingActionId to ConfirmationState.Resolving))
        }
        viewModelScope.launch {
            try {
                if (approve) source.approvePending(pendingActionId) else source.rejectPending(pendingActionId)
                _state.update {
                    it.copy(confirmations = it.confirmations + (pendingActionId to ConfirmationState.Handled))
                }
                // The server appends a marker message and any refreshed views, so
                // reload to pick them up (mirrors the web's refetch).
                loadThread()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (t: Throwable) {
                _state.update {
                    it.copy(
                        confirmations = it.confirmations + (pendingActionId to ConfirmationState.Failed),
                        error = t.message ?: "Couldn't update that confirmation",
                    )
                }
            }
        }
    }

    /**
     * Fold an action outcome into state: a plain write marks the row done, a
     * staged write surfaces its confirmation card inline.
     */
    private fun applyActionOutcome(
        outcome: ViewActionOutcome,
        taskId: String?,
    ) {
        if (outcome.needsConfirmation && outcome.confirmation != null) {
            val id = outcome.pendingActionId
                ?: ConfirmationPayload.from(outcome.confirmation.params).pendingActionId
            _state.update { current ->
                current.copy(
                    messages = current.messages + ChatMessage(
                        id = newId(),
                        role = ChatMessage.Role.Assistant,
                        text = "",
                        viewComponents = listOf(outcome.confirmation),
                        createdAt = now(),
                    ),
                    confirmations = if (id.isEmpty()) {
                        current.confirmations
                    } else {
                        current.confirmations + (id to ConfirmationState.Idle)
                    },
                )
            }
        } else if (taskId != null) {
            _state.update { it.copy(taskRows = it.taskRows + (taskId to TaskRowState.Completed)) }
            // Completing from a card writes server-side; reload so the row's
            // real status and any refreshed views are authoritative.
            loadThread()
        }
    }

    private fun planKey(messageId: String, index: Int): String = "$messageId:$index"

    /**
     * The block keys of every restored legacy `planner.dayPlan` card, seeded as
     * [PlanBlockState.Applied]. The card is a persisted artifact whose accept
     * state is unprovable in a fresh process, so it renders read-only rather
     * than offering a second Accept/Reject for a block that may already be a
     * real slot. The live Planner screen uses different components and is not
     * affected.
     */
    private fun restoredPlanBlocks(messages: List<ChatMessage>): Map<String, PlanBlockState> {
        val applied = LinkedHashMap<String, PlanBlockState>()
        for (message in messages) {
            for (component in message.viewComponents) {
                if (component.componentId != ViewComponentRouting.PLANNER_ID) continue
                for (index in DayPlan.from(component.params).blocks.indices) {
                    applied[planKey(message.id, index)] = PlanBlockState.Applied
                }
            }
        }
        return applied
    }

    private fun newId(): String = UUID.randomUUID().toString()

    companion object {
        /**
         * The text a photo-only turn sends (#137): the transcript bubble reads
         * "Photo" instead of rendering an empty user bubble.
         */
        const val ATTACHMENT_ONLY_MESSAGE = "Photo"

        /**
         * Build a factory that wires a [ConversationClient] from the paired
         * device token, read exactly like `TodayApi.java` does.
         */
        fun factory(
            client: ConversationTurnSource,
            daySource: DaySource? = null,
            displayName: String? = null,
            connectivity: ConnectivityMonitor? = null,
            threadSource: ConversationThreadSource? = client as? ConversationThreadSource,
            coachingSource: CoachingActionSource? = null,
        ): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T {
                    return ChatViewModel(
                        client = client,
                        threadSource = threadSource,
                        daySource = daySource,
                        displayName = displayName,
                        connectivity = connectivity,
                        coachingSource = coachingSource,
                    ) as T
                }
            }
    }
}
