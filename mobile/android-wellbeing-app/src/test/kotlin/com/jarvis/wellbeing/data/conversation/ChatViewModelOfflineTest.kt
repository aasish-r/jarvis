package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.data.cache.ConnectivityMonitor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * The offline gate (ADR-0031): with no network the transcript is read-only —
 * send is disabled — and a reconnect refreshes the cached slices automatically.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelOfflineTest {
    private val dispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun offlineDisablesSendingAndFlagsTheState() = runTest(dispatcher) {
        val turns = RecordingTurnSource()
        val vm = ChatViewModel(
            client = turns,
            pendingSource = null,
            threadSource = null,
            clock = { 0L },
            connectivity = FakeConnectivity(online = false),
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(vm.state.value.offline)
        assertFalse(vm.state.value.canSend)
        // The offline send was a no-op: no user bubble, no turn.
        assertTrue(vm.state.value.messages.isEmpty())
        assertEquals(0, turns.sent)
    }

    @Test
    fun onlineLeavesSendingEnabled() = runTest(dispatcher) {
        val vm = ChatViewModel(
            client = RecordingTurnSource(),
            pendingSource = null,
            threadSource = null,
            clock = { 0L },
            connectivity = FakeConnectivity(online = true),
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.onDraftChange("Hello")

        assertFalse(vm.state.value.offline)
        assertTrue(vm.state.value.canSend)
    }

    @Test
    fun reconnectRefreshesTheThread() = runTest(dispatcher) {
        val connectivity = FakeConnectivity(online = false)
        val thread = CountingThreadSource()
        val vm = ChatViewModel(
            client = RecordingTurnSource(),
            pendingSource = null,
            threadSource = thread,
            clock = { 0L },
            connectivity = connectivity,
        )
        dispatcher.scheduler.advanceUntilIdle()
        assertTrue(vm.state.value.offline)
        val loadsWhileOffline = thread.loads

        connectivity.setOnline(true)
        dispatcher.scheduler.advanceUntilIdle()

        assertFalse(vm.state.value.offline)
        assertTrue(thread.loads > loadsWhileOffline)
        assertEquals("cached message", vm.state.value.messages.single().text)
    }

    /** A network-aware monitor whose state the test can flip. */
    private class FakeConnectivity(online: Boolean) : ConnectivityMonitor {
        private val state = MutableStateFlow(online)
        override fun isOnline(): Boolean = state.value
        override fun onlineFlow(): Flow<Boolean> = state
        fun setOnline(value: Boolean) {
            state.value = value
        }
    }

    private class RecordingTurnSource : ConversationTurnSource {
        var sent = 0
        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            sent++
        }
    }

    private class CountingThreadSource : ConversationThreadSource {
        var loads = 0
        override suspend fun loadThread(): List<ChatMessage> {
            loads++
            return listOf(ChatMessage("m1", ChatMessage.Role.Assistant, "cached message"))
        }

        override suspend fun undo(actionId: String) = Unit
    }
}
