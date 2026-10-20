package com.jarvis.wellbeing.data.coaching

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The reason vocabulary is a closed, ordered set shared with the server and the
 * web (#178, design record §5.11). The picker order is part of the contract: "I
 * forgot" is first because it is the most common and the most fixable reason.
 */
class CommitmentReasonTest {

    @Test
    fun reasonsAreExactlyTheEightInDesignOrder() {
        assertEquals(
            listOf(
                "no-cue",
                "capacity",
                "too-hard",
                "unclear",
                "avoidance",
                "no-longer-matters",
                "context-changed",
                "replaced",
            ),
            CommitmentReason.all.map { it.wire },
        )
    }

    @Test
    fun labelsAreWhatTheReasonSoundsLike() {
        assertEquals("I forgot", CommitmentReason.NoCue.label)
        assertEquals("Life got in the way", CommitmentReason.Capacity.label)
        assertEquals("The step was too big", CommitmentReason.TooHard.label)
        assertEquals("I didn't know where to start", CommitmentReason.Unclear.label)
        assertEquals("I didn't want to", CommitmentReason.Avoidance.label)
        assertEquals("It doesn't matter any more", CommitmentReason.NoLongerMatters.label)
        assertEquals("Things changed", CommitmentReason.ContextChanged.label)
        assertEquals("I did something else instead", CommitmentReason.Replaced.label)
    }

    @Test
    fun everyReasonCarriesAMeaningAndANextStep() {
        CommitmentReason.all.forEach { reason ->
            assertTrue(reason.meaning.isNotBlank())
            assertTrue(reason.nextStep.isNotBlank())
        }
    }

    @Test
    fun anUnknownOrMissingReasonIsNullNeverADefault() {
        assertNull(CommitmentReason.fromWire(null))
        assertNull(CommitmentReason.fromWire(""))
        assertNull(CommitmentReason.fromWire("too-ambitious"))
        assertEquals(CommitmentReason.TooHard, CommitmentReason.fromWire("too-hard"))
    }

    @Test
    fun keptIsDoneOnTheWireAndIsTheOnlyReasonFreeOutcome() {
        assertEquals("Kept", DispositionOutcome.Done.label)
        assertEquals("done", DispositionOutcome.Done.wire)
        assertFalse(DispositionOutcome.Done.requiresReason)
        assertTrue(DispositionOutcome.Moved.requiresReason)
        assertTrue(DispositionOutcome.Dropped.requiresReason)
    }

    @Test
    fun outcomesParseFromTheWireAndRejectUnknowns() {
        assertEquals(DispositionOutcome.Done, DispositionOutcome.fromWire("done"))
        assertEquals(DispositionOutcome.Moved, DispositionOutcome.fromWire("moved"))
        assertEquals(DispositionOutcome.Dropped, DispositionOutcome.fromWire("dropped"))
        assertNull(DispositionOutcome.fromWire("kept"))
        assertNull(DispositionOutcome.fromWire(null))
    }

    @Test
    fun theClientActionIdMatchesTheWebSoRetriesDedupe() {
        val request = DispositionRequest.forItem(
            refType = DispositionRefType.Commitment,
            refId = "c1",
            outcome = DispositionOutcome.Moved,
            reason = CommitmentReason.Capacity,
        )
        assertEquals("commitment:c1:moved", request.clientActionId)
    }
}
