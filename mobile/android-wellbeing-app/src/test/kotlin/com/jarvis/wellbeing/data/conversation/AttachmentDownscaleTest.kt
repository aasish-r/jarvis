package com.jarvis.wellbeing.data.conversation

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Proves the pure downscale math behind the composer's photo pipeline (#137):
 * a large image is scaled down, a small one is left alone, and degenerate
 * sizes never produce an invalid sample size.
 */
class AttachmentDownscaleTest {

    @Test
    fun factorIsOneWhenTheImageFits() {
        assertEquals(1f, downscaleFactor(width = 800, height = 600, maxDimension = 1600))
        assertEquals(1f, downscaleFactor(width = 1600, height = 1600, maxDimension = 1600))
    }

    @Test
    fun factorShrinksTheLongestEdgeToTheBound() {
        // A 4× oversize landscape image scales by 1/4.
        assertEquals(0.25f, downscaleFactor(width = 6400, height = 4800, maxDimension = 1600))
        // Height is the longest edge here.
        assertEquals(0.5f, downscaleFactor(width = 1000, height = 3200, maxDimension = 1600))
    }

    @Test
    fun factorNeverUpscales() {
        assertEquals(1f, downscaleFactor(width = 10, height = 10, maxDimension = 1600))
    }

    @Test
    fun factorTreatsDegenerateSizesAsNoScaling() {
        assertEquals(1f, downscaleFactor(width = 0, height = 100, maxDimension = 1600))
        assertEquals(1f, downscaleFactor(width = 100, height = 0, maxDimension = 1600))
        assertEquals(1f, downscaleFactor(width = 100, height = 100, maxDimension = 0))
    }

    @Test
    fun sampleSizeIsOneWhenTheImageFits() {
        assertEquals(1, sampleSizeFor(width = 800, height = 600, maxDimension = 1600))
    }

    @Test
    fun sampleSizeDoublesUntilUnderTheBound() {
        // 6400 → 3200 → 1600 → 800; two halvings still ≥1600, so sample 4.
        assertEquals(4, sampleSizeFor(width = 6400, height = 6400, maxDimension = 1600))
        // 12800 needs three halvings to drop under 1600.
        assertEquals(8, sampleSizeFor(width = 12800, height = 12800, maxDimension = 1600))
    }

    @Test
    fun sampleSizeNeverReturnsZero() {
        assertEquals(1, sampleSizeFor(width = 0, height = 0, maxDimension = 1600))
        assertEquals(1, sampleSizeFor(width = 100, height = 100, maxDimension = 0))
    }

    @Test
    fun photoOnlyStateCanSend() {
        val state = ChatUiState(
            draft = "",
            attachment = AttachmentSlot.Selected(PendingAttachment(uri = "content://p")),
        )
        org.junit.Assert.assertTrue(state.canSend)
        org.junit.Assert.assertTrue(state.hasAttachment)
    }

    @Test
    fun blankDraftWithNoAttachmentCannotSend() {
        org.junit.Assert.assertFalse(ChatUiState(draft = "  ").canSend)
    }
}
