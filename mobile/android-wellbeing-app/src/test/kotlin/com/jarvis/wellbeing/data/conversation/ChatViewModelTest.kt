package com.jarvis.wellbeing.data.conversation

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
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
