package com.jarvis.wellbeing.ui.nav

import com.jarvis.wellbeing.R

/**
 * The two shell destinations (#577): Jarvis, the conversation and the home
 * tab, then Home (house icon), whose first screen is Today. Device settings
 * live in the sheet behind the header avatar, not in a tab.
 */
enum class JarvisTab(val label: String, val icon: Int) {
    Jarvis("Jarvis", R.drawable.ic_nav_chat),
    Home("Home", R.drawable.ic_nav_home),
}

/**
 * Resolve a saved tab ordinal back to its [JarvisTab], falling back to Jarvis.
 *
 * The shell saves the selected tab as an ordinal so it survives process death
 * (#144). A restored value can be null (fresh launch) or out of range (the enum
 * shrank between app versions), and in both cases Jarvis — the home tab — is
 * the safe destination rather than a crash.
 */
fun jarvisTabAt(index: Int?): JarvisTab =
    index?.let { JarvisTab.entries.getOrNull(it) } ?: JarvisTab.Jarvis

/**
 * One request to show a tab, from a notification tap (#577 AC14). The [serial]
 * makes two taps for the same tab distinct, so a warm tap always switches even
 * when the previous request named the same tab.
 */
data class TabRequest(val tab: JarvisTab, val serial: Long)
