package com.jarvis.wellbeing.ui.nav

import com.jarvis.wellbeing.R

/** The three shell destinations. Chat is home (mockup section 01). */
enum class JarvisTab(val label: String, val icon: Int) {
    Chat("Chat", R.drawable.ic_nav_chat),
    Today("Today", R.drawable.ic_nav_today),
    More("More", R.drawable.ic_nav_more),
}

/**
 * Resolve a saved tab ordinal back to its [JarvisTab], falling back to Chat.
 *
 * The shell saves the selected tab as an ordinal so it survives process death
 * (#144). A restored value can be null (fresh launch) or out of range (the enum
 * shrank between app versions), and in both cases Chat — the home tab — is the
 * safe destination rather than a crash.
 */
fun jarvisTabAt(index: Int?): JarvisTab =
    index?.let { JarvisTab.entries.getOrNull(it) } ?: JarvisTab.Chat
