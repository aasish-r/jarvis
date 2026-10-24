package com.jarvis.wellbeing.ui.bell

import com.jarvis.wellbeing.data.coaching.CoachingActionSource
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.ResolveRequest
import com.jarvis.wellbeing.data.coaching.ResolveResult
import com.jarvis.wellbeing.data.coaching.SkipResult
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.data.conversation.PendingSuggestionsSource
import java.time.LocalDate
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The shell's one bell source (#190): order, badge, ACK-only removal, and the
 * check-back's "Not now" going through the skip route rather than a dismissal.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class BellStateTest {
    private val today = LocalDate.parse("2026-10-20")

    @Test
    fun refreshOrdersTheAgendaAndDrivesTheOneBadge() = runTest {
        val pending = FakePending(
            mutableListOf(
                suggestion("task", "2026-10-20T09:00:00Z"),
                checkBack("s1"),
                suggestion("coaching_offer", "2026-10-20T08:00:00Z"),
            ),
        )
        val state = bell(pending)

        state.refresh()
        advanceUntilIdle()

        assertEquals(
            listOf("s1", "coaching_offer-2026-10-20T08:00:00Z", "task-2026-10-20T09:00:00Z"),
            state.items.map { it.id },
        )
        assertEquals("3", state.badge)
        assertFalse(state.loading)
    }

    @Test
    fun anEmptyAgendaHasNoBadge() = runTest {
        val state = bell(FakePending(mutableListOf()))
        state.refresh()
        advanceUntilIdle()
        assertNull(state.badge)
    }

    @Test
    fun approvingRemovesTheCardOnlyAfterTheServerAcks() = runTest {
        val pending = FakePending(mutableListOf(suggestion("task", "2026-10-20T09:00:00Z")))
        val state = bell(pending)
        state.refresh()
        advanceUntilIdle()

        state.approve("task-2026-10-20T09:00:00Z")
        advanceUntilIdle()

        assertEquals(listOf("task-2026-10-20T09:00:00Z"), pending.approved)
        assertTrue(state.items.isEmpty())
        assertNull(state.badge)
    }

    @Test
    fun aFailedWriteKeepsTheCardAndRaisesOneQuietLine() = runTest {
        val pending = FakePending(
            mutableListOf(suggestion("task", "2026-10-20T09:00:00Z")),
            failApprove = true,
        )
        val state = bell(pending)
        state.refresh()
        advanceUntilIdle()

        state.approve("task-2026-10-20T09:00:00Z")
        advanceUntilIdle()

        assertEquals(1, state.items.size)
        assertNotNull(state.notice)
        assertTrue(state.resolving.isEmpty())
    }

    @Test
    fun notNowOnACheckBackSkipsItInsteadOfDismissingIt() = runTest {
        val checkBack = checkBack("s1")
        val pending = FakePending(mutableListOf(checkBack))
        val coaching = FakeCoaching()
        val state = bell(pending, coaching)
        state.refresh()
        advanceUntilIdle()

        state.notNow(checkBack)
        advanceUntilIdle()

        assertEquals(listOf("s1"), coaching.skipped)
        assertTrue(pending.rejected.isEmpty())
        assertTrue(state.items.isEmpty())
    }

    @Test
    fun notNowOnAnOrdinarySuggestionRejectsIt() = runTest {
        val ordinary = suggestion("task", "2026-10-20T09:00:00Z")
        val pending = FakePending(mutableListOf(ordinary))
        val state = bell(pending)
        state.refresh()
        advanceUntilIdle()

        state.notNow(ordinary)
        advanceUntilIdle()

        assertEquals(listOf(ordinary.id), pending.rejected)
        assertTrue(state.items.isEmpty())
    }

    @Test
    fun aCheckBackResolveWritesTheTaskAndReReadsTheAgenda() = runTest {
        val checkBack = checkBack("s1")
        val pending = FakePending(mutableListOf(checkBack))
        val coaching = FakeCoaching()
        val state = bell(pending, coaching)
        state.refresh()
        advanceUntilIdle()

        val result = state.resolve(checkBack, DispositionOutcome.Done)
        advanceUntilIdle()

        assertNotNull(result)
        assertTrue(result!!.exceptionOrNull().toString(), result.isSuccess)
        assertEquals(DispositionOutcome.Done, coaching.resolved.single().outcome)
        assertEquals("task", coaching.resolved.single().refType.wire)
        assertEquals("c1", coaching.resolved.single().refId)
        assertNull(coaching.resolved.single().reason)
        // The agenda is re-read after the write; the server owns the removal.
        assertTrue(pending.loads >= 2)
    }

    @Test
    fun aDropWithoutAReasonIsWrittenLikeAnyOtherResolve() = runTest {
        val checkBack = checkBack("s1")
        val pending = FakePending(mutableListOf(checkBack))
        val coaching = FakeCoaching()
        val state = bell(pending, coaching)
        state.refresh()
        advanceUntilIdle()

        val result = state.resolve(checkBack, DispositionOutcome.Dropped, reason = null)
        advanceUntilIdle()

        assertNotNull(result)
        assertTrue(result!!.isSuccess)
        assertEquals(DispositionOutcome.Dropped, coaching.resolved.single().outcome)
        assertNull(coaching.resolved.single().reason)
        // The agenda is re-read after the ACK; the server owns the removal.
        assertTrue(pending.loads >= 2)
    }

    @Test
    fun anOutcomeTheServerDidNotAllowIsNotWritten() = runTest {
        // one_tap_done=false: done belongs to the conversation, not the card.
        val checkBack = checkBack("s1", oneTapDone = false)
        val coaching = FakeCoaching()
        val state = bell(FakePending(mutableListOf(checkBack)), coaching)
        state.refresh()
        advanceUntilIdle()

        assertNull(state.resolve(checkBack, DispositionOutcome.Done))
        val dropped = state.resolve(checkBack, DispositionOutcome.Dropped, DispositionReason.Capacity)
        assertTrue(dropped!!.isSuccess)
        assertEquals(1, coaching.resolved.size)
        assertEquals(DispositionOutcome.Dropped, coaching.resolved.single().outcome)
        assertEquals(DispositionReason.Capacity, coaching.resolved.single().reason)
    }

    @Test
    fun droppingARejectedCardRemovesItAndRefreshes() = runTest {
        val pending = FakePending(mutableListOf(checkBack("s1")))
        val state = bell(pending)
        state.refresh()
        advanceUntilIdle()

        // A 409 means it was resolved elsewhere: the next read no longer has it.
        pending.remove("s1")
        state.drop("s1")
        advanceUntilIdle()

        assertTrue(state.items.isEmpty())
    }

    private fun kotlinx.coroutines.test.TestScope.bell(
        pending: PendingSuggestionsSource,
        coaching: CoachingActionSource? = null,
    ) = BellState(
        pending = pending,
        coaching = coaching,
        scope = this,
        today = { today },
    )

    private fun checkBack(id: String, oneTapDone: Boolean = true) = PendingSuggestion(
        id = id,
        type = "coaching_check_back",
        bodyText = "You said “Run twice”. How did it go?",
        parsedData = mapOf(
            "task_id" to "c1",
            "what" to "Run twice",
            "expires_at" to "2026-10-20",
            "allowed_outcomes" to listOf("done", "dropped"),
            "one_tap_done" to oneTapDone,
        ),
        createdAt = "2026-10-20T07:00:00Z",
    )

    private fun suggestion(type: String, createdAt: String) = PendingSuggestion(
        id = "${type}-$createdAt",
        type = type,
        bodyText = "body",
        createdAt = createdAt,
    )

    private class FakePending(
        private val pending: MutableList<PendingSuggestion>,
        private val failApprove: Boolean = false,
    ) : PendingSuggestionsSource {
        val approved = mutableListOf<String>()
        val rejected = mutableListOf<String>()
        var loads = 0
            private set

        override suspend fun loadPending(): List<PendingSuggestion> {
            loads += 1
            return pending.toList()
        }

        fun remove(id: String) {
            pending.removeAll { it.id == id }
        }

        override suspend fun approve(id: String) {
            if (failApprove) throw IllegalStateException("nope")
            approved += id
            pending.removeAll { it.id == id }
        }

        override suspend fun reject(id: String) {
            rejected += id
            pending.removeAll { it.id == id }
        }
    }

    private class FakeCoaching : CoachingActionSource {
        val skipped = mutableListOf<String>()
        val resolved = mutableListOf<ResolveRequest>()
        val digested = mutableListOf<String>()

        override suspend fun resolve(request: ResolveRequest): ResolveResult {
            resolved += request
            return ResolveResult(
                item = null,
                nextStep = "Shrink this week.",
                dayLine = "3 planned",
            )
        }

        override suspend fun skipCheckBack(suggestionId: String): SkipResult {
            skipped += suggestionId
            return SkipResult(skipped = true, suppressedUntil = "2026-10-21T00:00:00+01:00")
        }

        override suspend fun answerDigest(
            itemId: String,
            outcome: DispositionOutcome,
            reason: DispositionReason?,
        ) {
            digested += itemId
        }
    }
}
