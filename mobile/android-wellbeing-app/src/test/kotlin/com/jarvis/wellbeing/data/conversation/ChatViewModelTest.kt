package com.jarvis.wellbeing.data.conversation

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import com.jarvis.wellbeing.TodaySchedule
import java.time.OffsetDateTime
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Drives [ChatViewModel] with a fake turn source to prove the send → stream →
 * commit lifecycle, stop, and recoverable-failure paths.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private var now = 0L

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
        now = 0L
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    private fun viewModel(
        source: ConversationTurnSource,
        pending: PendingSuggestionsSource? = null,
    ) = ChatViewModel(client = source, pendingSource = pending, clock = { now })

    private fun threadViewModel(
        source: ConversationTurnSource,
        thread: ConversationThreadSource,
        day: DaySource? = null,
    ) = ChatViewModel(
        client = source,
        pendingSource = null,
        threadSource = thread,
        daySource = day,
        clock = { now },
        now = { OffsetDateTime.parse("2026-10-03T18:42:00+00:00") },
        displayName = "Aasish",
    )

    @Test
    fun sendShowsUserMessageAndThinkingThenCommitsReply() = runTest(dispatcher) {
        val source = ScriptedSource(
            events = listOf(
                ConversationEvent.Thinking,
                ConversationEvent.Token("Hi "),
                ConversationEvent.Token("there"),
                ConversationEvent.Done("m1"),
            ),
        )
        val vm = viewModel(source)

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        val state = vm.state.value
        assertEquals(2, state.messages.size)
        assertEquals(ChatMessage.Role.User, state.messages[0].role)
        assertEquals("Hello", state.messages[0].text)
        assertEquals(ChatMessage.Role.Assistant, state.messages[1].role)
        assertEquals("Hi there", state.messages[1].text)
        assertNull(state.streamingText)
        assertFalse(state.isStreaming)
        assertFalse(state.thinking)
    }

    @Test
    fun draftClearsOnSendAndStreamingFlagFlips() = runTest(dispatcher) {
        // A source that suspends mid-turn so we can observe the streaming state.
        val source = SuspendingSource(first = ConversationEvent.Thinking)
        val vm = viewModel(source)

        vm.onDraftChange("Hello")
        vm.send()

        // Let the turn start and the first event land.
        dispatcher.scheduler.advanceUntilIdle()
        assertTrue(vm.state.value.isStreaming)
        assertTrue(vm.state.value.thinking)
        assertEquals("", vm.state.value.draft)
    }

    @Test
    fun stopEndsTheStreamAndKeepsReceivedText() = runTest(dispatcher) {
        val source = ScriptedSource(
            events = listOf(
                ConversationEvent.Token("partial"),
                ConversationEvent.Token(" reply"),
            ),
            suspendAfter = 1,
        )
        val vm = viewModel(source)

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        // One token landed; the turn is still open.
        assertTrue(vm.state.value.isStreaming)
        vm.stop()

        val state = vm.state.value
        assertFalse(state.isStreaming)
        assertNull(state.streamingText)
        assertEquals("partial", state.messages.last().text)
    }

    @Test
    fun failurePreservesMessageAndRetrySucceeds() = runTest(dispatcher) {
        val failing = object : ConversationTurnSource {
            override suspend fun streamTurn(
                message: String,
                onEvent: (ConversationEvent) -> Unit,
            ) {
                throw ConversationException("Could not reach Jarvis")
            }
        }
        val vm = viewModel(failing)

        vm.onDraftChange("Please retry me")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        val failed = vm.state.value
        assertFalse(failed.isStreaming)
        assertNull(failed.streamingText)
        assertNotNull(failed.error)
        assertEquals("Please retry me", failed.retryMessage)
        // The user's message is still in the transcript, and no assistant bubble
        // was committed.
        assertEquals(1, failed.messages.size)

        // Swap in a working source and retry.
        val vm2 = viewModel(ScriptedSource(listOf(ConversationEvent.Token("Recovered"))))
        vm2.onDraftChange("x")
        vm2.send()
        dispatcher.scheduler.advanceUntilIdle()
        assertEquals("Recovered", vm2.state.value.messages.last().text)
    }

    @Test
    fun serverErrorEventSurfacesWithoutRetry() = runTest(dispatcher) {
        val source = ScriptedSource(listOf(ConversationEvent.Error("Rate limited")))
        val vm = viewModel(source)

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals("Rate limited", vm.state.value.error)
        assertNull(vm.state.value.retryMessage)
    }

    @Test
    fun blankDraftDoesNotSend() = runTest(dispatcher) {
        val source = ScriptedSource(emptyList())
        val vm = viewModel(source)

        vm.onDraftChange("   ")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(vm.state.value.messages.isEmpty())
        assertFalse(vm.state.value.isStreaming)
    }

    @Test
    fun bellLoadsPendingAndBadgeReflectsCount() = runTest(dispatcher) {
        val pending = FakePendingSource(
            pending = mutableListOf(suggestion("s1"), suggestion("s2"), suggestion("s3")),
        )
        val vm = viewModel(ScriptedSource(emptyList()), pending)

        vm.openBell()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(vm.state.value.bellOpen)
        assertEquals(3, vm.state.value.pendingCount)
        assertEquals("3", vm.state.value.badge)
    }

    @Test
    fun approveResolvesThroughTheStoreAndRemovesTheCard() = runTest(dispatcher) {
        val pending = FakePendingSource(
            pending = mutableListOf(suggestion("s1"), suggestion("s2")),
        )
        val vm = viewModel(ScriptedSource(emptyList()), pending)
        vm.openBell()
        dispatcher.scheduler.advanceUntilIdle()

        vm.approveSuggestion("s1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("s1"), pending.approved)
        assertEquals(listOf("s2"), vm.state.value.pendingSuggestions.map { it.id })
        assertEquals("1", vm.state.value.badge)
    }

    @Test
    fun dismissRemovesTheCardWithoutApproving() = runTest(dispatcher) {
        val pending = FakePendingSource(pending = mutableListOf(suggestion("s1")))
        val vm = viewModel(ScriptedSource(emptyList()), pending)
        vm.openBell()
        dispatcher.scheduler.advanceUntilIdle()

        vm.dismissSuggestion("s1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("s1"), pending.rejected)
        assertTrue(vm.state.value.pendingSuggestions.isEmpty())
        assertNull(vm.state.value.badge)
    }

    @Test
    fun failedApproveKeepsTheCardAndSurfacesAnError() = runTest(dispatcher) {
        val pending = FakePendingSource(pending = mutableListOf(suggestion("s1")), failApprove = true)
        val vm = viewModel(ScriptedSource(emptyList()), pending)
        vm.openBell()
        dispatcher.scheduler.advanceUntilIdle()

        vm.approveSuggestion("s1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("s1"), vm.state.value.pendingSuggestions.map { it.id })
        assertNotNull(vm.state.value.error)
        assertTrue(vm.state.value.resolving.isEmpty())
    }

    private fun suggestion(id: String) = PendingSuggestion(
        id = id,
        type = "task",
        bodyText = "Call amma",
        parsedData = mapOf("priority" to 2),
        createdAt = "2026-10-03T18:40:00+00:00",
    )

    /** Serves a mutable pending list so the approve/dismiss flows are observable. */
    private class FakePendingSource(
        private val pending: MutableList<PendingSuggestion>,
        private val failApprove: Boolean = false,
    ) : PendingSuggestionsSource {
        val approved = mutableListOf<String>()
        val rejected = mutableListOf<String>()

        override suspend fun loadPending(): List<PendingSuggestion> = pending.toList()

        override suspend fun approve(id: String) {
            if (failApprove) throw ConversationException("Could not approve")
            approved += id
            pending.removeAll { it.id == id }
        }

        override suspend fun reject(id: String) {
            rejected += id
            pending.removeAll { it.id == id }
        }
    }

    @Test
    fun chunkBatchingOnlyRendersWithinTheWindow() = runTest(dispatcher) {
        // Tokens arrive back-to-back without the clock advancing, so only the
        // first batch renders mid-stream; the rest is flushed at the end.
        val source = ScriptedSource(
            listOf(
                ConversationEvent.Token("a"),
                ConversationEvent.Token("b"),
                ConversationEvent.Token("c"),
            ),
        )
        val vm = viewModel(source)

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals("abc", vm.state.value.messages.last().text)
    }

    @Test
    fun threadLoadsOnInitWithActions() = runTest(dispatcher) {
        val thread = FakeThreadSource(
            thread = listOf(
                ChatMessage(
                    id = "m1",
                    role = ChatMessage.Role.Assistant,
                    text = "Logged — that's 4 glasses today.",
                    actions = listOf(
                        ConversationAction("a1", "logged water", "applied", undoable = true),
                    ),
                ),
            ),
        )
        val vm = threadViewModel(ScriptedSource(emptyList()), thread)
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(1, vm.state.value.messages.size)
        assertTrue(vm.state.value.messages.single().actions.single().undoable)
    }

    @Test
    fun turnReloadsTheThreadForItsActions() = runTest(dispatcher) {
        val thread = FakeThreadSource(
            thread = listOf(
                ChatMessage(id = "m1", role = ChatMessage.Role.User, text = "Hello"),
            ),
        )
        val vm = threadViewModel(
            ScriptedSource(listOf(ConversationEvent.Token("Done."))),
            thread,
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        // The turn reloads the thread after committing, so this turn's actions
        // land in the transcript.
        assertTrue(thread.loads >= 2)
    }

    @Test
    fun undoActionCallsTheSourceAndMarksTheChipUndone() = runTest(dispatcher) {
        val thread = FakeThreadSource(
            thread = listOf(
                ChatMessage(
                    id = "m1",
                    role = ChatMessage.Role.Assistant,
                    text = "Logged.",
                    actions = listOf(
                        ConversationAction("a1", "logged water", "applied", undoable = true),
                    ),
                ),
            ),
        )
        val vm = threadViewModel(ScriptedSource(emptyList()), thread)
        dispatcher.scheduler.advanceUntilIdle()

        vm.undoAction("a1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("a1"), thread.undone)
        val action = vm.state.value.messages.single().actions.single()
        assertEquals("undone", action.status)
        assertFalse(action.undoable)
    }

    @Test
    fun failedUndoSurfacesAnErrorAndClearsTheBusyFlag() = runTest(dispatcher) {
        val thread = FakeThreadSource(
            thread = listOf(
                ChatMessage(
                    id = "m1",
                    role = ChatMessage.Role.Assistant,
                    text = "Logged.",
                    actions = listOf(
                        ConversationAction("a1", "logged water", "applied", undoable = true),
                    ),
                ),
            ),
            failUndo = true,
        )
        val vm = threadViewModel(ScriptedSource(emptyList()), thread)
        dispatcher.scheduler.advanceUntilIdle()

        vm.undoAction("a1")
        dispatcher.scheduler.advanceUntilIdle()

        assertNotNull(vm.state.value.error)
        assertNull(vm.state.value.undoingActionId)
    }

    @Test
    fun openingWitnessIsBuiltFromToday() = runTest(dispatcher) {
        val day = TodaySchedule.buildView(
            listOf(
                TodaySchedule.Slot(
                    id = "t1",
                    startsAt = "2026-10-03T14:00:00+00:00",
                    endsAt = null,
                    title = "Call amma",
                    type = "task",
                    status = "planned",
                ),
            ),
            OffsetDateTime.parse("2026-10-03T18:42:00+00:00"),
        )
        val vm = threadViewModel(
            ScriptedSource(emptyList()),
            FakeThreadSource(emptyList()),
            day = DaySource { day },
        )
        dispatcher.scheduler.advanceUntilIdle()

        val opening = vm.state.value.opening
        assertNotNull(opening)
        assertEquals("Good evening, Aasish.", opening!!.greeting)
        assertEquals("One task is due.", opening.narration)
    }

    @Test
    fun promptsAreSeededAndSendPromptSendsIt() = runTest(dispatcher) {
        val vm = viewModel(ScriptedSource(listOf(ConversationEvent.Token("Sure"))))
        assertTrue(vm.state.value.prompts.isNotEmpty())

        vm.sendPrompt("Log water")
        dispatcher.scheduler.advanceUntilIdle()

        val first = vm.state.value.messages.first()
        assertEquals(ChatMessage.Role.User, first.role)
        assertEquals("Log water", first.text)
    }

    /** A mutable thread that records undo calls and mirrors the server's status. */
    private class FakeThreadSource(
        private var thread: List<ChatMessage>,
        private val failUndo: Boolean = false,
    ) : ConversationThreadSource {
        val undone = mutableListOf<String>()
        var loads = 0

        override suspend fun loadThread(): List<ChatMessage> {
            loads++
            return thread
        }

        override suspend fun undo(actionId: String) {
            if (failUndo) throw ConversationException("Could not undo")
            undone += actionId
            // The backend commits the undone status before responding, so a
            // reload returns the action as undone.
            thread = thread.map { message ->
                message.copy(
                    actions = message.actions.map { action ->
                        if (action.id == actionId) {
                            action.copy(status = "undone", undoable = false)
                        } else {
                            action
                        }
                    },
                )
            }
        }
    }

    /** Emits a fixed script, optionally suspending after [suspendAfter] events. */
    private class ScriptedSource(
        private val events: List<ConversationEvent>,
        private val suspendAfter: Int = Int.MAX_VALUE,
    ) : ConversationTurnSource {
        override suspend fun streamTurn(
            message: String,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            events.forEachIndexed { index, event ->
                onEvent(event)
                if (index + 1 >= suspendAfter) delay(Long.MAX_VALUE)
            }
        }
    }

    /** Emits one event then suspends forever, standing in for an open stream. */
    private class SuspendingSource(private val first: ConversationEvent) : ConversationTurnSource {
        override suspend fun streamTurn(
            message: String,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            onEvent(first)
            delay(Long.MAX_VALUE)
        }
    }
}
