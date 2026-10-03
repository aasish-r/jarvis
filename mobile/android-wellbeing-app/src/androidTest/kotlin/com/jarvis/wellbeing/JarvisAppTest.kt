package com.jarvis.wellbeing

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Shell smoke test: Chat is home, and each tab reveals its placeholder. */
@RunWith(AndroidJUnit4::class)
class JarvisAppTest {
    @get:Rule
    val composeRule = createAndroidComposeRule<MainActivity>()

    @Test
    fun chatIsTheDefaultTab() {
        composeRule.onNodeWithTag("screen_chat").assertIsDisplayed()
    }

    @Test
    fun tabsSwitchPlaceholderScreens() {
        composeRule.onNodeWithText("Today").performClick()
        composeRule.onNodeWithTag("screen_today").assertIsDisplayed()

        composeRule.onNodeWithText("More").performClick()
        composeRule.onNodeWithTag("screen_more").assertIsDisplayed()

        composeRule.onNodeWithText("Chat").performClick()
        composeRule.onNodeWithTag("screen_chat").assertIsDisplayed()
    }
}
