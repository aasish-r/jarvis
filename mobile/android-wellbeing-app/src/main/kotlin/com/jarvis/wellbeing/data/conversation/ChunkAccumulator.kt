package com.jarvis.wellbeing.data.conversation

/**
 * Batches streamed assistant text into ~[windowMillis] chunks for rendering.
 *
 * The server can emit many small `token` events in quick succession; appending
 * each one straight to the UI would re-layout the reply per token. Instead the
 * accumulator holds characters until the window elapses, then hands back the
 * whole batch (mockup B2: "Text lands in ~100 ms batches"). [flush] releases
 * whatever is pending at the end of a turn, and [clear] drops it after a
 * server `reset`.
 */
class ChunkAccumulator(private val windowMillis: Long = DEFAULT_WINDOW_MILLIS) {
    private val pending = StringBuilder()
    private var lastEmitAt = -windowMillis

    /** The full reply received so far, batched or not. */
    val text: String get() = committed.toString()

    private val committed = StringBuilder()

    /** Append a token and return the batch to show, or null when still buffering. */
    fun append(token: String, nowMillis: Long): String? {
        if (token.isEmpty()) return null
        pending.append(token)
        if (nowMillis - lastEmitAt < windowMillis) return null
        return emit(nowMillis)
    }

    /** Release any buffered text; returns it, or null when nothing is pending. */
    fun flush(nowMillis: Long): String? {
        if (pending.isEmpty()) return null
        return emit(nowMillis)
    }

    /** Drop both buffered and committed text (a server `reset`). */
    fun clear() {
        pending.setLength(0)
        committed.setLength(0)
        lastEmitAt = -windowMillis
    }

    private fun emit(nowMillis: Long): String {
        val batch = pending.toString()
        committed.append(batch)
        pending.setLength(0)
        lastEmitAt = nowMillis
        return batch
    }

    companion object {
        const val DEFAULT_WINDOW_MILLIS = 100L
    }
}
