package com.jarvis.wellbeing.ui.more

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.jarvis.wellbeing.ui.components.JarvisPlaceholderScreen

@Composable
fun MoreScreen(modifier: Modifier = Modifier) {
    JarvisPlaceholderScreen(
        eyebrow = "More",
        heading = "More",
        body = "Settings, pairing, and account details will live here.",
        screenTag = "screen_more",
        modifier = modifier,
    )
}
