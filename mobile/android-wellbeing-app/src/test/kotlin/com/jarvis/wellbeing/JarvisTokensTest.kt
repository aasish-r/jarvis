package com.jarvis.wellbeing

import androidx.compose.ui.graphics.Color
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.theme.AccentGold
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
        assertEquals(Color(0xFFFAF7F2), BgPage)
        assertEquals(Color(0xFFFFFFFF), BgCard)
        assertEquals(Color(0xFFE4DDD1), BorderDefault)
        assertEquals(Color(0xFF2D2A26), TextPrimary)
        assertEquals(Color(0xFFC89B63), AccentGold)
    }

    @Test
    fun tabsAreChatTodayMoreWithChatFirst() {
        assertEquals(listOf("Chat", "Today", "More"), JarvisTab.entries.map { it.label })
        assertEquals(JarvisTab.Chat, JarvisTab.entries.first())
    }
}
