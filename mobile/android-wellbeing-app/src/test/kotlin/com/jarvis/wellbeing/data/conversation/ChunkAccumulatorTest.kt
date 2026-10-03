package com.jarvis.wellbeing.data.conversation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Guards the ~100 ms render batching (mockup B2, decision 10). */
class ChunkAccumulatorTest {

    @Test
    fun firstTokenEmitsImmediately() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        assertEquals("a", accumulator.append("a", nowMillis = 0))
    }

    @Test
    fun tokensWithinTheWindowAreBufferedThenBatched() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        assertEquals("a", accumulator.append("a", nowMillis = 0))
        assertNull(accumulator.append("b", nowMillis = 30))
        assertNull(accumulator.append("c", nowMillis = 80))
        // The next token arrives once the window has elapsed, releasing b+c+d.
        assertEquals("bcd", accumulator.append("d", nowMillis = 120))
    }

    @Test
    fun textAccumulatesAcrossBatches() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        accumulator.append("Hello ", nowMillis = 0)
        accumulator.append("world", nowMillis = 200)
        assertEquals("Hello world", accumulator.text)
    }

    @Test
    fun flushReleasesTheSubWindowRemainder() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        accumulator.append("a", nowMillis = 0)
        assertNull(accumulator.append("b", nowMillis = 10))
        assertEquals("b", accumulator.flush(nowMillis = 20))
        assertEquals("ab", accumulator.text)
    }

    @Test
    fun flushWithNothingPendingReturnsNull() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        assertNull(accumulator.flush(nowMillis = 5))
    }

    @Test
    fun clearDropsEverything() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        accumulator.append("gone", nowMillis = 0)
        accumulator.clear()
        assertEquals("", accumulator.text)
        // After a reset the next token emits immediately again.
        assertEquals("fresh", accumulator.append("fresh", nowMillis = 0))
    }

    @Test
    fun emptyTokensAreIgnored() {
        val accumulator = ChunkAccumulator(windowMillis = 100)
        assertNull(accumulator.append("", nowMillis = 0))
        assertEquals("", accumulator.text)
    }
}
