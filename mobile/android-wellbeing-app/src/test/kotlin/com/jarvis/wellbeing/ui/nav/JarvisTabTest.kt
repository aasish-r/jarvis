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
    fun missingIndexFallsBackToJarvis() {
        assertEquals(JarvisTab.Jarvis, jarvisTabAt(null))
    }

    @Test
    fun outOfRangeIndexFallsBackToJarvis() {
        assertEquals(JarvisTab.Jarvis, jarvisTabAt(-1))
        assertEquals(JarvisTab.Jarvis, jarvisTabAt(JarvisTab.entries.size))
    }
}
