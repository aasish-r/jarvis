package com.jarvis.wellbeing.data.coaching

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The reason vocabulary is a closed, ordered set shared with the server and the
 * web (#178, design record §5.11). The picker order is part of the contract: "I
 * forgot" is first because it is the most common and the most fixable reason.
 *
 * The outcome vocabulary is two words — `done | dropped` — and neither needs a
 * reason (ADR-0035). `moved` is not an outcome: rescheduling is a plan edit.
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
    fun theOnlyOutcomesAreDoneAndDropped() {
        assertEquals(
            listOf("done", "dropped"),
            DispositionOutcome.entries.map { it.wire },
        )
        assertEquals("Done", DispositionOutcome.Done.label)
        assertEquals("Dropped", DispositionOutcome.Dropped.label)
    }

    @Test
    fun movedIsNoLongerAnOutcome() {
        // A moved item is an ordinary reschedule and records no outcome.
        assertNull(DispositionOutcome.fromWire("moved"))
        assertNull(DispositionOutcome.fromWire("postponed"))
        assertNull(DispositionOutcome.fromWire(null))
    }

    @Test
    fun outcomesParseFromTheWire() {
        assertEquals(DispositionOutcome.Done, DispositionOutcome.fromWire("done"))
        assertEquals(DispositionOutcome.Dropped, DispositionOutcome.fromWire("dropped"))
    }

    @Test
    fun bothOutcomesAllowNoReasonAndCarryOneWhenGiven() {
        // Done is explicit about having none; a drop is allowed to record none.
        val done = ResolveRequest(
            refType = DispositionRefType.Task,
            refId = "c1",
            outcome = DispositionOutcome.Done,
        )
        assertNull(done.reason)

        val dropped = ResolveRequest(
            refType = DispositionRefType.Task,
            refId = "c1",
            outcome = DispositionOutcome.Dropped,
            reason = DispositionReason.Capacity,
        )
        assertEquals(DispositionOutcome.Dropped, dropped.outcome)
        assertEquals(DispositionReason.Capacity, dropped.reason)

        val droppedWithoutReason = ResolveRequest(
            refType = DispositionRefType.TimeBlock,
            refId = "b1",
            outcome = DispositionOutcome.Dropped,
        )
        assertNull(droppedWithoutReason.reason)
    }
}
