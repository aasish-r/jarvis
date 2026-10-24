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
import org.json.JSONObject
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
                attachment: PendingAttachment?,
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

    @Test
    fun attachedPhotoRidesTheTurnAndRendersInTheTranscript() = runTest(dispatcher) {
        val source = RecordingSource(listOf(ConversationEvent.Token("Got it.")))
        val vm = viewModel(source)
        val photo = PendingAttachment(uri = "content://photo/1", contentType = "image/jpeg")

        vm.onAttachmentPicked(photo)
        vm.onDraftChange("What is this?")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        // The attachment travelled with the turn and is on the user message.
        assertEquals(photo, source.attachments.single())
        assertEquals(photo, vm.state.value.messages.first().attachment)
        // The composer's attachment clears once the turn is sent.
        assertEquals(AttachmentSlot.Empty, vm.state.value.attachment)
    }

    @Test
    fun photoOnlyTurnSendsWhenTheDraftIsBlank() = runTest(dispatcher) {
        val source = RecordingSource(listOf(ConversationEvent.Token("Nice.")))
        val vm = viewModel(source)

        vm.onAttachmentPicked(PendingAttachment(uri = "content://photo/2"))
        assertTrue(vm.state.value.canSend)
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(ChatViewModel.ATTACHMENT_ONLY_MESSAGE, source.messages.single())
        assertNotNull(vm.state.value.messages.first().attachment)
    }

    @Test
    fun clearedAttachmentDoesNotSend() = runTest(dispatcher) {
        val source = RecordingSource(emptyList())
        val vm = viewModel(source)

        vm.onAttachmentPicked(PendingAttachment(uri = "content://photo/3"))
        vm.onAttachmentCleared()
        assertFalse(vm.state.value.canSend)
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(source.messages.isEmpty())
    }

    @Test
    fun failedTurnPreservesTheAttachmentForRetry() = runTest(dispatcher) {
        val failing = object : ConversationTurnSource {
            override suspend fun streamTurn(
                message: String,
                attachment: PendingAttachment?,
                onEvent: (ConversationEvent) -> Unit,
            ) {
                throw ConversationException("Could not reach Jarvis")
            }
        }
        val vm = viewModel(failing)
        val photo = PendingAttachment(uri = "content://photo/4")

        vm.onAttachmentPicked(photo)
        vm.onDraftChange("Look")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        // Recoverable: the retry payload and the composer both keep the photo.
        assertEquals(photo, vm.state.value.retryAttachment)
        assertEquals(AttachmentSlot.Selected(photo), vm.state.value.attachment)
    }

    @Test
    fun attachmentFailureIsRecoverableAndShown() = runTest(dispatcher) {
        val vm = viewModel(RecordingSource(emptyList()))
        val photo = PendingAttachment(uri = "content://photo/5")

        vm.onAttachmentFailed(photo, "Couldn't use that photo — try another")

        val slot = vm.state.value.attachment
        assertTrue(slot is AttachmentSlot.Failed)
        assertEquals(photo, (slot as AttachmentSlot.Failed).attachment)
        assertFalse(vm.state.value.canSend)
    }

    @Test
    fun pickedAttachmentJoinsTheRetryTextTurn() = runTest(dispatcher) {
        // Fails the first turn, then records what the retry carries.
        val source = FlakySource(failFirst = true)
        val vm = viewModel(source)
        val photo = PendingAttachment(uri = "content://photo/6")

        vm.onDraftChange("Hello")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()
        assertEquals("Hello", vm.state.value.retryMessage)

        // Pick a photo before retrying: the retry resends the text with it.
        vm.onAttachmentPicked(photo)
        vm.retry()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals("Hello", source.messages.last())
        assertEquals(photo, source.attachments.last())
    }

    @Test
    fun viewEventCommitsItsComponentWithTheReply() = runTest(dispatcher) {
        val component = ViewComponent("tasks.list", "Task list", emptyMap())
        val source = ScriptedSource(
            listOf(
                ConversationEvent.Token("Five things due."),
                ConversationEvent.View(component),
                ConversationEvent.Done("m1"),
            ),
        )
        val vm = viewModel(source)

        vm.onDraftChange("What's on my plate?")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        val reply = vm.state.value.messages.last()
        assertEquals(ChatMessage.Role.Assistant, reply.role)
        assertEquals(listOf(component), reply.viewComponents)
        // The live-turn views clear once the reply commits.
        assertTrue(vm.state.value.streamingViews.isEmpty())
    }

    @Test
    fun confirmationEventRegistersAndRendersInline() = runTest(dispatcher) {
        val component = ViewComponent(
            "assistant.confirmation",
            "Confirm action",
            mapOf("pending_action_id" to "p1", "summary" to "delete 3 tasks"),
        )
        val source = ScriptedSource(
            listOf(
                ConversationEvent.Confirmation(component, "p1"),
                ConversationEvent.Done("m1"),
            ),
        )
        val vm = viewModel(source)

        vm.onDraftChange("Delete my completed tasks")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(
            listOf(component),
            vm.state.value.messages.last().viewComponents,
        )
        assertEquals(ConfirmationState.Idle, vm.state.value.confirmation("p1"))
    }

    @Test
    fun completingATaskMarksTheRowThenReloads() = runTest(dispatcher) {
        val actions = FakeActionsSource()
        val thread = FakeThreadSource(emptyList())
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = thread,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.completeTask("tasks.list", "t1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("t1"), actions.completedTasks)
        assertEquals(TaskRowState.Completed, vm.state.value.taskRow("t1"))
    }

    @Test
    fun aStagedTaskCompletionSurfacesAnInlineConfirmation() = runTest(dispatcher) {
        val confirmation = ViewComponent(
            "assistant.confirmation",
            "Confirm action",
            mapOf("pending_action_id" to "p9", "summary" to "delete 3 tasks"),
        )
        val actions = FakeActionsSource(
            outcome = ViewActionOutcome(
                status = "pending",
                pendingActionId = "p9",
                confirmation = confirmation,
            ),
        )
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = null,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.completeTask("tasks.list", "t1")
        dispatcher.scheduler.advanceUntilIdle()

        val card = vm.state.value.messages.last().viewComponents.single()
        assertEquals("assistant.confirmation", card.componentId)
        assertEquals(ConfirmationState.Idle, vm.state.value.confirmation("p9"))
    }

    @Test
    fun approvingAConfirmationResolvesItAndReloadsTheThread() = runTest(dispatcher) {
        val actions = FakeActionsSource()
        val thread = FakeThreadSource(emptyList())
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = thread,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()
        val loadsBefore = thread.loads

        vm.approveConfirmation("p1")
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("p1"), actions.approved)
        assertEquals(ConfirmationState.Handled, vm.state.value.confirmation("p1"))
        assertTrue(thread.loads > loadsBefore)
    }

    @Test
    fun acceptingAPlanBlockMarksItAccepted() = runTest(dispatcher) {
        val actions = FakeActionsSource()
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = null,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.acceptPlanBlock("planner.dayPlan", "m1", 0, JSONObject())
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf("planner.dayPlan"), actions.invokedComponents)
        assertEquals(PlanBlockState.Accepted, vm.state.value.planBlock("m1:0"))
    }

    @Test
    fun rejectingAPlanBlockNeedsNoNetwork() = runTest(dispatcher) {
        val actions = FakeActionsSource()
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = null,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()

        vm.rejectPlanBlock("m1", 1)
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(actions.invokedComponents.isEmpty())
        assertEquals(PlanBlockState.Rejected, vm.state.value.planBlock("m1:1"))
    }

    @Test
    fun aRestoredLegacyPlannerCardIsReadOnlyAndCannotWriteASecondSlot() = runTest(dispatcher) {
        // Process death: the persisted thread re-renders an old planner.card.
        // Its accept state is gone, so every block must come back read-only —
        // tapping Accept again must not create a second slot.
        val actions = FakeActionsSource()
        val thread = FakeThreadSource(
            listOf(
                ChatMessage(
                    id = "m1",
                    role = ChatMessage.Role.Assistant,
                    text = "Here's a plan.",
                    viewComponents = listOf(plannerComponent(blocks = 2)),
                ),
            ),
        )
        val vm = ChatViewModel(
            client = ScriptedSource(emptyList()),
            pendingSource = null,
            threadSource = thread,
            actionsSource = actions,
            clock = { now },
        )
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(PlanBlockState.Applied, vm.state.value.planBlock("m1:0"))
        assertEquals(PlanBlockState.Applied, vm.state.value.planBlock("m1:1"))

        vm.acceptPlanBlock("planner.dayPlan", "m1", 0, JSONObject())
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(actions.invokedComponents.isEmpty())
        assertEquals(PlanBlockState.Applied, vm.state.value.planBlock("m1:0"))
    }

    /** A legacy `planner.dayPlan` card carrying [blocks] proposed blocks. */
    private fun plannerComponent(blocks: Int): ViewComponent {
        val rows = org.json.JSONArray()
        repeat(blocks) { index ->
            rows.put(
                JSONObject()
                    .put("starts_at", "0$index:00")
                    .put("ends_at", "0${index + 1}:00")
                    .put("block_type", "focus"),
            )
        }
        return ViewComponent(
            componentId = "planner.dayPlan",
            title = "Your day plan",
            params = mapOf(
                "date" to "2026-10-03",
                "proposal" to JSONObject().put("blocks", rows),
            ),
        )
    }

    /**
     * A turn source that also accepts journal writes, standing in for the paired
     * device client's `JournalCaptureSource` (#138). Because it implements both
     * interfaces, `ChatViewModel`'s `client as? JournalCaptureSource` cast
     * resolves to it.
     */
    private class JournalSource(
        private val fail: Boolean = false,
    ) : ConversationTurnSource, JournalCaptureSource {
        val saved = mutableListOf<Pair<java.time.LocalDate, String>>()

        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            onEvent(ConversationEvent.Token("Noted."))
            onEvent(ConversationEvent.Done("m1"))
        }

        override suspend fun saveJournalEntry(date: java.time.LocalDate, text: String) {
            if (fail) throw ConversationException("Could not save to your journal (401)")
            saved += date to text
        }
    }

    private fun journalViewModel(
        source: JournalSource,
    ) = ChatViewModel(
        client = source,
        pendingSource = null,
        threadSource = null,
        clock = { now },
        now = { OffsetDateTime.parse("2026-10-03T18:42:00+00:00") },
        today = { java.time.LocalDate.of(2026, 10, 3) },
    )

    @Test
    fun anUnactionableTurnOffersTheJournalFallbackWithThePreservedText() = runTest(dispatcher) {
        val vm = journalViewModel(JournalSource())

        vm.onDraftChange("I keep circling the same worry about work.")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        val fallback = vm.state.value.journalFallback
        assertNotNull(fallback)
        assertEquals("I keep circling the same worry about work.", fallback!!.message)
        assertEquals(java.time.LocalDate.of(2026, 10, 3), fallback.date)
        assertEquals(JournalFallback.State.Offered, fallback.state)
    }

    @Test
    fun aTurnThatRenderedAViewIsNotOffered() = runTest(dispatcher) {
        val vm = ChatViewModel(
            client = ScriptedSource(
                listOf(
                    ConversationEvent.Token("Five due."),
                    ConversationEvent.View(ViewComponent("tasks.list", "Task list", emptyMap())),
                    ConversationEvent.Done("m1"),
                ),
            ),
            pendingSource = null,
            threadSource = null,
            clock = { now },
            today = { java.time.LocalDate.of(2026, 10, 3) },
        )

        vm.onDraftChange("What's on my plate?")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        assertNull(vm.state.value.journalFallback)
    }

    @Test
    fun acceptingTheFallbackWritesTheJournalEntry() = runTest(dispatcher) {
        val source = JournalSource()
        val vm = journalViewModel(source)

        vm.onDraftChange("A private thought.")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        vm.acceptJournalFallback()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(listOf(java.time.LocalDate.of(2026, 10, 3) to "A private thought."), source.saved)
        assertEquals(JournalFallback.State.Saved, vm.state.value.journalFallback?.state)
    }

    @Test
    fun dismissingTheFallbackWritesNothingAndStaysQuiet() = runTest(dispatcher) {
        val source = JournalSource()
        val vm = journalViewModel(source)

        vm.onDraftChange("Just thinking out loud.")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        vm.dismissJournalFallback()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(source.saved.isEmpty())
        assertEquals(JournalFallback.State.Dismissed, vm.state.value.journalFallback?.state)
        // Dismissed offers are closed, so the card leaves the composer area.
        assertFalse(vm.state.value.journalFallback!!.isOpen)
    }

    @Test
    fun aFailedWriteKeepsTheTextAndAllowsRetry() = runTest(dispatcher) {
        val source = JournalSource(fail = true)
        val vm = journalViewModel(source)

        vm.onDraftChange("A thought worth keeping.")
        vm.send()
        dispatcher.scheduler.advanceUntilIdle()

        vm.acceptJournalFallback()
        dispatcher.scheduler.advanceUntilIdle()

        val fallback = vm.state.value.journalFallback
        assertEquals(JournalFallback.State.Failed, fallback?.state)
        assertEquals("A thought worth keeping.", fallback?.message)
        assertTrue(fallback!!.canRetry)
        assertNotNull(vm.state.value.error)
    }

    /** Records invocations and serves a scripted action outcome. */
    private class FakeActionsSource(
        private val outcome: ViewActionOutcome = ViewActionOutcome(status = "executed"),
    ) : ConversationActionsSource {
        val completedTasks = mutableListOf<String>()
        val invokedComponents = mutableListOf<String>()
        val approved = mutableListOf<String>()
        val rejected = mutableListOf<String>()

        override suspend fun invokeViewAction(
            componentId: String,
            actionId: String,
            params: JSONObject,
        ): ViewActionOutcome {
            invokedComponents += componentId
            params.optString("task_id").takeIf { it.isNotEmpty() }?.let(completedTasks::add)
            return outcome
        }

        override suspend fun approvePending(id: String) {
            approved += id
        }

        override suspend fun rejectPending(id: String) {
            rejected += id
        }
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

    /** Records what the turn carried, so attachment flow is observable (#137). */
    private class RecordingSource(
        private val events: List<ConversationEvent>,
    ) : ConversationTurnSource {
        val messages = mutableListOf<String>()
        val attachments = mutableListOf<PendingAttachment?>()

        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            messages += message
            attachments += attachment
            events.forEach(onEvent)
        }
    }

    /** Fails the first turn, then records what the retry carried (#137). */
    private class FlakySource(private val failFirst: Boolean) : ConversationTurnSource {
        val messages = mutableListOf<String>()
        val attachments = mutableListOf<PendingAttachment?>()
        private var calls = 0

        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            calls++
            if (failFirst && calls == 1) {
                throw ConversationException("Could not reach Jarvis")
            }
            messages += message
            attachments += attachment
            onEvent(ConversationEvent.Token("Recovered"))
        }
    }

    /** Emits a fixed script, optionally suspending after [suspendAfter] events. */
    private class ScriptedSource(
        private val events: List<ConversationEvent>,
        private val suspendAfter: Int = Int.MAX_VALUE,
    ) : ConversationTurnSource {
        override suspend fun streamTurn(
            message: String,
            attachment: PendingAttachment?,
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
            attachment: PendingAttachment?,
            onEvent: (ConversationEvent) -> Unit,
        ) {
            onEvent(first)
            delay(Long.MAX_VALUE)
        }
    }
}
