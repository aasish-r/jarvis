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
class DispositionReasonTest {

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
            DispositionReason.all.map { it.wire },
        )
    }

    @Test
    fun labelsAreWhatTheReasonSoundsLike() {
        assertEquals("I forgot", DispositionReason.NoCue.label)
        assertEquals("Life got in the way", DispositionReason.Capacity.label)
        assertEquals("The step was too big", DispositionReason.TooHard.label)
        assertEquals("I didn't know where to start", DispositionReason.Unclear.label)
        assertEquals("I didn't want to", DispositionReason.Avoidance.label)
        assertEquals("It doesn't matter any more", DispositionReason.NoLongerMatters.label)
        assertEquals("Things changed", DispositionReason.ContextChanged.label)
        assertEquals("I did something else instead", DispositionReason.Replaced.label)
    }

    @Test
    fun everyReasonCarriesAMeaningAndANextStep() {
        DispositionReason.all.forEach { reason ->
            assertTrue(reason.meaning.isNotBlank())
            assertTrue(reason.nextStep.isNotBlank())
        }
    }

    @Test
    fun anUnknownOrMissingReasonIsNullNeverADefault() {
        assertNull(DispositionReason.fromWire(null))
        assertNull(DispositionReason.fromWire(""))
        assertNull(DispositionReason.fromWire("too-ambitious"))
        assertEquals(DispositionReason.TooHard, DispositionReason.fromWire("too-hard"))
    }

    @Test
    fun doneIsTheOnlyReasonFreeOutcome() {
        assertEquals("Done", DispositionOutcome.Done.label)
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
        assertNull(DispositionOutcome.fromWire("postponed"))
        assertNull(DispositionOutcome.fromWire(null))
    }

    @Test
    fun theClientActionIdMatchesTheWebSoRetriesDedupe() {
        val request = DispositionRequest.forItem(
            refType = DispositionRefType.Task,
            refId = "c1",
            outcome = DispositionOutcome.Moved,
            reason = DispositionReason.Capacity,
        )
        assertEquals("task:c1:moved", request.clientActionId)
    }
}
