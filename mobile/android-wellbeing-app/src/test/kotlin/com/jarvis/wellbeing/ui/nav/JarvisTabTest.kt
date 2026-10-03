package com.jarvis.wellbeing.ui.nav

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * The saved-index resolver behind the shell's selected tab (#144): a restored
 * ordinal must land on its tab, and a missing or stale one must fall back to
 * Chat rather than crashing the shell.
 */
class JarvisTabTest {

    @Test
    fun everyTabResolvesFromItsOrdinal() {
        JarvisTab.entries.forEach { tab ->
            assertEquals(tab, jarvisTabAt(tab.ordinal))
        }
    }

    @Test
    fun missingIndexFallsBackToChat() {
        assertEquals(JarvisTab.Chat, jarvisTabAt(null))
    }

    @Test
    fun outOfRangeIndexFallsBackToChat() {
        assertEquals(JarvisTab.Chat, jarvisTabAt(-1))
        assertEquals(JarvisTab.Chat, jarvisTabAt(JarvisTab.entries.size))
    }
}
