package com.jarvis.wellbeing.ui.nav

import com.jarvis.wellbeing.R

/** The three shell destinations. Chat is home (mockup section 01). */
enum class JarvisTab(val label: String, val icon: Int) {
    Chat("Chat", R.drawable.ic_nav_chat),
    Today("Today", R.drawable.ic_nav_today),
    More("More", R.drawable.ic_nav_more),
}
