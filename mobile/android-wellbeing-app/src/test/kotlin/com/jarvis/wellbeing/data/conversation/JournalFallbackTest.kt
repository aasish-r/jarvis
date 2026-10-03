package com.jarvis.wellbeing.data.conversation

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The no-loss journal fallback policy and offer text (#138). */
class JournalFallbackTest {

    private val date = LocalDate.of(2026, 10, 3)

    @Test
    fun aTurnThatAppliedNoActionAndRenderedNoViewIsOffered() {
        assertTrue(
            shouldOfferJournalFallback(
                message = "I've been thinking about switching jobs.",
                hadAction = false,
                hadView = false,
            ),
        )
    }

    @Test
    fun aTurnWithARecordedActionIsNotOffered() {
        assertFalse(
            shouldOfferJournalFallback("Log 2 glasses of water", hadAction = true, hadView = false),
        )
    }

    @Test
    fun aTurnThatRenderedAViewIsNotOffered() {
        // A View Component — including a staged confirmation — is a Capability
        // result, so the input already has a home.
        assertFalse(
            shouldOfferJournalFallback("What's on my plate?", hadAction = false, hadView = true),
        )
    }

    @Test
    fun aBlankMessageIsNeverOffered() {
        assertFalse(shouldOfferJournalFallback("   ", hadAction = false, hadView = false))
    }

    @Test
    fun anOfferedFallbackIsOpenAndRetryableOnlyWhenFailed() {
        val offered = JournalFallback(message = "a thought", date = date)
        assertEquals(JournalFallback.State.Offered, offered.state)
        assertTrue(offered.isOpen)
        assertFalse(offered.canRetry)

        val failed = offered.copy(state = JournalFallback.State.Failed)
        assertTrue(failed.isOpen)
        assertTrue(failed.canRetry)
    }

    @Test
    fun savedAndDismissedFallbacksAreClosed() {
        assertFalse(JournalFallback("x", date, JournalFallback.State.Saved).isOpen)
        assertFalse(JournalFallback("x", date, JournalFallback.State.Dismissed).isOpen)
    }

    @Test
    fun aSavedFallbackStaysVisibleButADismissedOneDoesNot() {
        assertTrue(JournalFallback("x", date, JournalFallback.State.Saved).isVisible)
        assertFalse(JournalFallback("x", date, JournalFallback.State.Dismissed).isVisible)
    }

    @Test
    fun theOfferPromptChangesWithState() {
        val base = JournalFallback("a thought", date)
        assertEquals("No action taken. Save this to your journal?", base.prompt)
        assertEquals(
            "Saved to your journal.",
            base.copy(state = JournalFallback.State.Saved).prompt,
        )
        assertEquals(
            "Couldn't save that — try again?",
            base.copy(state = JournalFallback.State.Failed).prompt,
        )
    }
}
