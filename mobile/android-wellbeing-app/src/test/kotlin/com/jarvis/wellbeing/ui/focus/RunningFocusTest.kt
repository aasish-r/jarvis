package com.jarvis.wellbeing.ui.focus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** The header chip's read of the running Focus session (#577 AC7). */
class RunningFocusTest {

    @Test
    fun parsesTheRunningWindow() {
        val focus = RunningFocus.parse(
            """{"now":"2026-12-13T10:42:00Z","running":{"time_block_id":"slot-1","title":"Jarvis UX revamp",""" +
                """"starts_at":"2026-12-13T10:00:00+00:00","ends_at":"2026-12-13T11:30:00+00:00","source":"session"}}""",
        )
        assertEquals("slot-1", focus?.slotId)
        assertEquals("Jarvis UX revamp", focus?.title)
    }

    @Test
    fun aPlannedBlockThatIsPausingIsNotTheRunningSession() {
        // #577 P10: the chip shows only the running session (the one Finish
        // ends); a planned focus block covering now pauses apps but has no chip.
        assertNull(
            RunningFocus.parse(
                """{"running":{"time_block_id":"slot-2","title":"Deep work",""" +
                    """"starts_at":"2026-12-13T10:00:00+00:00","ends_at":"2026-12-13T11:30:00+00:00","source":"planned"}}""",
            ),
        )
    }

    @Test
    fun nothingRunningOrGarbageHidesTheChip() {
        assertNull(RunningFocus.parse("""{"now":"2026-12-13T10:42:00Z","running":null}"""))
        assertNull(RunningFocus.parse("not json"))
        assertNull(RunningFocus.parse("""{"running":{"title":"no id","starts_at":"2026-12-13T10:00:00Z"}}"""))
    }

    @Test
    fun elapsedReadsMinutesAndSecondsThenHours() {
        assertEquals("42:00", RunningFocus.elapsedLabel(0L, 42 * 60_000L))
        assertEquals("1:02:03", RunningFocus.elapsedLabel(0L, (3600 + 123) * 1000L))
        assertEquals("00:00", RunningFocus.elapsedLabel(10_000L, 0L))
    }
}
