package com.jarvis.wellbeing.ui.chat

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.jarvis.wellbeing.ui.components.JarvisPlaceholderScreen

@Composable
fun ChatScreen(modifier: Modifier = Modifier) {
    JarvisPlaceholderScreen(
        eyebrow = "Jarvis",
        heading = "Good evening.",
        body = "Chat is home. Ask about your day, your plans, or anything Jarvis has noticed.",
        screenTag = "screen_chat",
        modifier = modifier,
    )
}
