package com.jarvis.wellbeing

import androidx.compose.ui.graphics.Color
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.theme.AccentGold
import com.jarvis.wellbeing.ui.theme.AccentGoldFill
import com.jarvis.wellbeing.ui.theme.BgCard
import com.jarvis.wellbeing.ui.theme.BgPage
import com.jarvis.wellbeing.ui.theme.BorderDefault
import com.jarvis.wellbeing.ui.theme.TextPrimary
import org.junit.Assert.assertEquals
import org.junit.Test

/** Guards the web-token -> Compose-color mapping and the shell's tab order. */
class JarvisTokensTest {
    @Test
    fun colorsMirrorIndexCss() {
        // Look A (#570 G1): warm paper ground, no white cards, umber accent.
        assertEquals(Color(0xFFF7F4EE), BgPage)
        assertEquals(Color(0xFFF1ECE2), BgCard)
        assertEquals(Color(0xFFDDD5C6), BorderDefault)
        assertEquals(Color(0xFF1F1C18), TextPrimary)
        assertEquals(Color(0xFF8A5A1F), AccentGold)
        assertEquals(Color(0xFFC89B63), AccentGoldFill)
    }

    @Test
    fun tabsAreJarvisThenHome() {
        assertEquals(listOf("Jarvis", "Home"), JarvisTab.entries.map { it.label })
        assertEquals(JarvisTab.Jarvis, JarvisTab.entries.first())
    }
}
