package com.jarvis.wellbeing.ui.today

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.jarvis.wellbeing.ui.components.JarvisPlaceholderScreen

@Composable
fun TodayScreen(modifier: Modifier = Modifier) {
    JarvisPlaceholderScreen(
        eyebrow = "Today",
        heading = "Today",
        body = "Your schedule, focus check-ins, and Health Connect sync will live here.",
        screenTag = "screen_today",
        modifier = modifier,
    )
}
