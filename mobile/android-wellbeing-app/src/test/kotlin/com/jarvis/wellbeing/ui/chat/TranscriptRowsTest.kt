package com.jarvis.wellbeing.ui.chat

import com.jarvis.wellbeing.data.conversation.ChatMessage
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The day-divider grouping pass behind the transcript list (mockup A1). */
class TranscriptRowsTest {

    private fun at(value: String) = OffsetDateTime.parse(value)

    private fun message(id: String, day: String, hour: Int) = ChatMessage(
        id = id,
        role = ChatMessage.Role.Assistant,
        text = id,
        createdAt = at("2026-10-${day}T${hour.toString().padStart(2, '0')}:00:00+00:00"),
    )

    @Test
    fun firstTurnAndDayChangesGetADivider() {
        val now = at("2026-10-03T18:42:00+00:00")
        val rows = transcriptRows(
            listOf(
                message("m1", "03", 9),
                message("m2", "03", 18),
                message("m3", "04", 8),
            ),
            now,
        )

        assertTrue(rows[0].showDivider)
        assertEquals("Today · 9:00 am", rows[0].dividerLabel)
        assertFalse(rows[1].showDivider)
        assertNull(rows[1].dividerLabel)
        assertTrue(rows[2].showDivider)
        assertEquals("Oct 4 · 8:00 am", rows[2].dividerLabel)
    }

    @Test
    fun messagesWithoutATimestampNeverForceADivider() {
        val now = at("2026-10-03T18:42:00+00:00")
        val rows = transcriptRows(
            listOf(
                ChatMessage(id = "m1", role = ChatMessage.Role.User, text = "hi"),
                message("m2", "03", 10),
            ),
            now,
        )
        assertFalse(rows[0].showDivider)
        // The undated turn must not consume the "first" slot for m2's divider.
        assertTrue(rows[1].showDivider)
    }
}
