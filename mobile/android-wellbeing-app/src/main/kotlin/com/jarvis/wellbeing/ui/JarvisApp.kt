package com.jarvis.wellbeing.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.jarvis.wellbeing.ui.chat.ChatScreen
import com.jarvis.wellbeing.ui.more.MoreScreen
import com.jarvis.wellbeing.ui.nav.JarvisBottomBar
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.nav.jarvisTabAt
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.today.TodayScreen

/**
 * The 3-tab shell. Tab state is saved across rotation; #131 can swap the
 * `when` for a NavHost without touching [JarvisBottomBar].
 *
 * [initialTab] seeds the selected tab from a notification deep-link (#139);
 * null keeps Chat, the home tab, as the default.
 */
@Composable
fun JarvisApp(initialTab: JarvisTab? = null) {
    val tokens = LocalJarvisTokens.current
    var selectedIndex by rememberSaveable {
        mutableIntStateOf((initialTab ?: JarvisTab.Chat).ordinal)
    }
    val selected = jarvisTabAt(selectedIndex)

    Scaffold(
        containerColor = tokens.bgPage,
        bottomBar = {
            JarvisBottomBar(
                selected = selected,
                onSelect = { selectedIndex = it.ordinal },
            )
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            when (selected) {
                JarvisTab.Chat -> ChatScreen(
                    onOpenToday = { selectedIndex = JarvisTab.Today.ordinal },
                )
                JarvisTab.Today -> TodayScreen()
                JarvisTab.More -> MoreScreen()
            }
        }
    }
}
