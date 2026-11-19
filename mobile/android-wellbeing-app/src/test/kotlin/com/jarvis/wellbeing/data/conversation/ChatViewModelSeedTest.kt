package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.data.coaching.CoachingActionSource
import com.jarvis.wellbeing.data.coaching.CoachingCheckBack
import com.jarvis.wellbeing.data.coaching.CoachingDayItem
import com.jarvis.wellbeing.data.coaching.CoachingSeedRequest
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.DispositionPhase
import com.jarvis.wellbeing.data.coaching.DispositionRefType
import com.jarvis.wellbeing.data.coaching.ResolveRequest
import com.jarvis.wellbeing.data.coaching.ResolveResult
import com.jarvis.wellbeing.data.coaching.SeedPayload
import com.jarvis.wellbeing.data.coaching.SkipResult
import java.time.LocalDate
import java.time.OffsetDateTime
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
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
 * The seeded check-back (#190): Chat asks for the coach's persisted question,
 * never composes one, holds at most one seed while a turn streams, and keeps the
 * disposition card honest through failure and a 409.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class ChatViewModelSeedTest {
    private val dispatcher = StandardTestDispatcher()
    private val now = OffsetDateTime.parse("2026-10-20T15:00:00+01:00")
    private val today = LocalDate.parse("2026-10-20")

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun requestingASeedAppendsTheServersQuestionAndShowsTheCard() = runTest(dispatcher) {
        val seed = FakeSeed()
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(request())
        advanceUntilIdle()

        val state = vm.state.value
        assertEquals(1, state.messages.size)
        assertEquals(ChatMessage.Role.Assistant, state.messages.single().role)
        assertEquals(seed.payload.message, state.messages.single().text)
        assertNotNull(state.seedCard)
        assertEquals("Run twice this week", state.seedCard!!.title)
        assertEquals("Due yesterday", state.seedCard!!.timingLine)
        assertEquals(
            listOf(DispositionOutcome.Done, DispositionOutcome.Dropped),
            state.seedCard!!.outcomes,
        )
        assertNull(state.seedNotice)
    }

    @Test
    fun retappingTheSameCardDoesNotAskTheServerTwice() = runTest(dispatcher) {
        val seed = FakeSeed()
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(request())
        advanceUntilIdle()
        vm.requestSeed(request())
        advanceUntilIdle()

        assertEquals(1, seed.calls)
        assertEquals(1, vm.state.value.messages.size)
    }

    @Test
    fun openingTheSameCheckBackAfterProcessDeathDoesNotDuplicateTheQuestion() = runTest(dispatcher) {
        // A fresh process has no in-memory seed key: the persisted thread already
        // holds the question and the server is the authority. Asking again must
        // return that message and leave exactly one copy in the transcript.
        val seed = FakeSeed()
        val thread = FakeThread(
            listOf(ChatMessage(id = "m-seed", role = ChatMessage.Role.Assistant, text = seed.payload.message)),
        )
        val vm = viewModel(ScriptedSource(emptyList()), seed, thread = thread)
        advanceUntilIdle()
        assertEquals(1, vm.state.value.messages.size)

        vm.requestSeed(request())
        advanceUntilIdle()

        assertEquals(1, seed.calls)
        assertEquals(1, vm.state.value.messages.count { it.id == "m-seed" })
    }

    @Test
    fun aSeedRequestedMidTurnWaitsForTheReplyAndNeverCancelsIt() = runTest(dispatcher) {
        val turn = GateSource()
        val seed = FakeSeed()
        val vm = viewModel(turn, seed)

        vm.onDraftChange("Hello")
        vm.send()
        advanceUntilIdle()
        assertTrue(vm.state.value.isStreaming)

        vm.requestSeed(request())
        advanceUntilIdle()

        assertEquals(0, seed.calls)
        assertEquals("Opening when this reply finishes", vm.state.value.seedNotice)
        assertTrue(vm.state.value.isStreaming)

        turn.gate.complete(Unit)
        advanceUntilIdle()

        assertEquals(1, seed.calls)
        assertFalse(vm.state.value.isStreaming)
        assertNull(vm.state.value.seedNotice)
        // The user's turn and the seeded question are both in the transcript.
        assertEquals(listOf("Hello", "Done.", seed.payload.message), vm.state.value.messages.map { it.text })
    }

    @Test
    fun aFailedSeedKeepsTheCardInTheBellAndShowsAQuietLine() = runTest(dispatcher) {
        val seed = FakeSeed(failure = ConversationException("offline"))
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(request())
        advanceUntilIdle()

        assertNotNull(vm.state.value.seedNotice)
        assertNull(vm.state.value.seedCard)
        assertTrue(vm.state.value.messages.isEmpty())
        assertNull(vm.state.value.seedRejectedId)
    }

    @Test
    fun aConflictDropsTheCardAndAsksTheShellToRefreshTheBell() = runTest(dispatcher) {
        val seed = FakeSeed(failure = ConversationConflictException("resolved"))
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(request())
        advanceUntilIdle()

        assertEquals("s1", vm.state.value.seedRejectedId)
        assertNull(vm.state.value.seedCard)
        assertTrue(vm.state.value.messages.isEmpty())

        vm.acknowledgeSeedRejected()
        assertNull(vm.state.value.seedRejectedId)
    }

    @Test
    fun doneIsOneTapAndShowsTheServersNextStep() = runTest(dispatcher) {
        val coaching = FakeCoaching()
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), coaching)
        vm.requestSeed(request())
        advanceUntilIdle()

        vm.resolveSeed(DispositionOutcome.Done)
        advanceUntilIdle()

        val card = vm.state.value.seedCard!!
        assertEquals(DispositionPhase.Saved, card.phase)
        assertEquals("Done", card.resolvedLabel)
        assertEquals("Shrink this week, or take a capacity week.", card.nextStep)
        assertEquals(DispositionOutcome.Done, coaching.resolved.single().outcome)
        assertNull(coaching.resolved.single().reason)
    }

    @Test
    fun droppedCarriesAnOptionalReason() = runTest(dispatcher) {
        val coaching = FakeCoaching()
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), coaching)
        vm.requestSeed(request())
        advanceUntilIdle()

        vm.resolveSeed(DispositionOutcome.Dropped, DispositionReason.Capacity)
        advanceUntilIdle()

        val card = vm.state.value.seedCard!!
        assertEquals(DispositionPhase.Saved, card.phase)
        assertEquals("Dropped — Life got in the way", card.resolvedLabel)
        val resolve = coaching.resolved.single()
        assertEquals(DispositionOutcome.Dropped, resolve.outcome)
        assertEquals(DispositionReason.Capacity, resolve.reason)
    }

    @Test
    fun aDropWithoutAReasonIsWrittenLikeAnyOtherResolve() = runTest(dispatcher) {
        val coaching = FakeCoaching()
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), coaching)
        vm.requestSeed(request())
        advanceUntilIdle()

        vm.resolveSeed(DispositionOutcome.Dropped, reason = null)
        advanceUntilIdle()

        val card = vm.state.value.seedCard!!
        assertEquals(DispositionPhase.Saved, card.phase)
        assertEquals("Dropped", card.resolvedLabel)
        assertEquals(DispositionOutcome.Dropped, coaching.resolved.single().outcome)
        assertNull(coaching.resolved.single().reason)
    }

    @Test
    fun theResolvedLineIsRenderedFromTheServersItemNotTheLocalGuess() = runTest(dispatcher) {
        // The item is the record: a status/reason pair the card did not compute
        // must drive the resolved line.
        val coaching = FakeCoaching(
            resolvedItem = CoachingDayItem(
                refType = DispositionRefType.Task,
                refId = "c1",
                title = "Run twice this week",
                status = "dropped",
                minutes = null,
                reason = DispositionReason.ContextChanged,
            ),
        )
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), coaching)
        vm.requestSeed(request())
        advanceUntilIdle()

        vm.resolveSeed(DispositionOutcome.Dropped, DispositionReason.Capacity)
        advanceUntilIdle()

        val card = vm.state.value.seedCard!!
        assertEquals("Dropped — Things changed", card.resolvedLabel)
        assertEquals(DispositionReason.ContextChanged, card.reason)
    }

    @Test
    fun aFailedWriteLeavesTheCardAndAllowsAnotherTry() = runTest(dispatcher) {
        val coaching = FakeCoaching(failure = IllegalStateException("server"))
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), coaching)
        vm.requestSeed(request())
        advanceUntilIdle()

        vm.resolveSeed(DispositionOutcome.Done)
        advanceUntilIdle()

        val card = vm.state.value.seedCard!!
        assertEquals(DispositionPhase.Failed, card.phase)
        assertNotNull(card.error)
        assertNull(card.resolvedLabel)
        assertEquals(
            listOf(DispositionOutcome.Done, DispositionOutcome.Dropped),
            card.outcomes,
        )
    }

    @Test
    fun laterDropsTheCardAndTalkItThroughOnlyQuietsTheNextStep() = runTest(dispatcher) {
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed(), FakeCoaching())
        vm.requestSeed(request())
        advanceUntilIdle()
        vm.resolveSeed(DispositionOutcome.Done)
        advanceUntilIdle()

        vm.talkItThroughSeed()
        assertNull(vm.state.value.seedCard!!.nextStep)
        assertEquals(DispositionPhase.Saved, vm.state.value.seedCard!!.phase)

        vm.dismissSeedCard()
        assertNull(vm.state.value.seedCard)
    }

    @Test
    fun aSeedWithoutCheckBackMetadataShowsTheQuestionButNoCard() = runTest(dispatcher) {
        val vm = viewModel(ScriptedSource(emptyList()), FakeSeed())
        vm.requestSeed(CoachingSeedRequest(suggestionId = "s1", checkBack = null))
        advanceUntilIdle()

        assertEquals(1, vm.state.value.messages.size)
        assertNull(vm.state.value.seedCard)
    }

    @Test
    fun aFinanceSuggestionIsOpenedNotSeededAsACheckBack() = runTest(dispatcher) {
        val seed = FakeSeed()
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(
            CoachingSeedRequest(suggestionId = "r1", checkBack = null, type = "finance_renewal"),
        )
        advanceUntilIdle()

        assertEquals(listOf("r1"), seed.opened)
        assertEquals(0, seed.calls)
        assertNull(vm.state.value.seedCard)
        assertNull(vm.state.value.seedRejectedId)
    }

    @Test
    fun anAlreadyResolvedFinanceSuggestionRefreshesTheBell() = runTest(dispatcher) {
        val seed = FakeSeed(failure = ConversationConflictException("409"))
        val vm = viewModel(ScriptedSource(emptyList()), seed)

        vm.requestSeed(
            CoachingSeedRequest(suggestionId = "r1", checkBack = null, type = "finance_renewal"),
        )
        advanceUntilIdle()

        assertEquals("r1", vm.state.value.seedRejectedId)
    }

    private fun kotlinx.coroutines.test.TestScope.viewModel(
        turn: ConversationTurnSource,
        seed: CoachingSeedSource,
        coaching: CoachingActionSource? = null,
        thread: ConversationThreadSource? = null,
    ) = ChatViewModel(
        client = turn,
        pendingSource = null,
        threadSource = thread,
        seedSource = seed,
        coachingSource = coaching,
        now = { now },
        today = { today },
    )

    private fun request() = CoachingSeedRequest(
        suggestionId = "s1",
        checkBack = CoachingCheckBack(
            suggestionId = "s1",
            taskId = "c1",
            what = "Run twice this week",
            dueAt = today.minusDays(1),
            expiresAt = today,
            signalKind = "task_overdue",
            allowedOutcomes = listOf(
                DispositionOutcome.Done,
                DispositionOutcome.Dropped,
            ),
            oneTapDone = true,
            delivery = "priority_bell",
        ),
    )

    private class FakeSeed(
        private val failure: Throwable? = null,
    ) : CoachingSeedSource {
        var calls = 0
            private set
        val payload = SeedPayload(
            messageId = "m-seed",
            message = "You said “Run twice this week”. How did it go?",
        )

        val opened = mutableListOf<String>()

        override suspend fun seedCheckBack(suggestionId: String): SeedPayload {
            calls += 1
            failure?.let { throw it }
            return payload
        }

        override suspend fun openSuggestion(suggestionId: String) {
            failure?.let { throw it }
            opened += suggestionId
        }
    }

    private class FakeCoaching(
        private val failure: Throwable? = null,
        private val resolvedItem: CoachingDayItem? = null,
    ) : CoachingActionSource {
        val resolved = mutableListOf<ResolveRequest>()

        override suspend fun resolve(request: ResolveRequest): ResolveResult {
            failure?.let { throw it }
            resolved += request
            return ResolveResult(
                item = resolvedItem,
                nextStep = request.reason?.nextStep
                    ?: "Shrink this week, or take a capacity week.",
                dayLine = null,
            )
        }

        override suspend fun skipCheckBack(suggestionId: String): SkipResult =
            SkipResult(skipped = true, suppressedUntil = null)

        override suspend fun answerDigest(
            itemId: String,
            outcome: DispositionOutcome,
            reason: DispositionReason?,
        ) = Unit
    }

    /** Emits a thinking event, waits on [gate], then finishes the reply. */
    private class GateSource : ConversationTurnSource {
        val gate = CompletableDeferred<Unit>()

        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            onEvent(ConversationEvent.Thinking)
            gate.await()
            onEvent(ConversationEvent.Token("Done."))
        }
    }

    private class ScriptedSource(
        private val events: List<ConversationEvent>,
    ) : ConversationTurnSource {
        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            events.forEach(onEvent)
        }
    }

    /** The persisted transcript a fresh process loads before it seeds anything. */
    private class FakeThread(
        private val messages: List<ChatMessage>,
    ) : ConversationThreadSource {
        override suspend fun loadThread(): List<ChatMessage> = messages

        override suspend fun undo(actionId: String) = Unit
    }
}
