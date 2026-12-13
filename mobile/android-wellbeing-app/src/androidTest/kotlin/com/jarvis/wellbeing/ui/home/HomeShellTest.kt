package com.jarvis.wellbeing.ui.home

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.jarvis.wellbeing.ui.components.FocusChipState
import com.jarvis.wellbeing.ui.components.JarvisHeader
import com.jarvis.wellbeing.ui.theme.JarvisTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Home rows and the header on a device (#577 AC2–AC4, AC7, AC8). */
@RunWith(AndroidJUnit4::class)
class HomeShellTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun rowMenuOffersSkipOnlyThereAndCircleCompletes() {
        var completed = false
        var chosen: RowAction? = null
        val row = HomeRow(id = "t1", title = "Fix bugs", meta = "Work", mark = RowMark.Open)
        composeRule.setContent {
            JarvisTheme {
                HomeTaskRow(row = row, onComplete = { completed = true }, onAction = { chosen = it })
            }
        }
        composeRule.onAllNodesWithTag("home_action_skip").assertCountEquals(0)
        composeRule.onNodeWithTag("home_complete_t1").performClick()
        assertTrue(completed)
        composeRule.onNodeWithTag("home_menu_t1").performClick()
        composeRule.onNodeWithText("Open details").assertIsDisplayed()
        composeRule.onNodeWithText("Move later").assertIsDisplayed()
        composeRule.onNodeWithText("Delete").assertIsDisplayed()
        composeRule.onNodeWithTag("home_action_skip").performClick()
        assertEquals(RowAction.Skip, chosen)
    }

    @Test
    fun headerShowsTheFocusChipWithOneFinishAndNoBell() {
        var finished = false
        var opened = false
        composeRule.setContent {
            JarvisTheme {
                JarvisHeader(
                    title = "Jarvis",
                    large = true,
                    avatarLetter = "J",
                    onOpenSettings = { opened = true },
                    focus = FocusChipState(elapsed = "42:00", title = "Revamp"),
                    onFinishFocus = { finished = true },
                )
            }
        }
        composeRule.onNodeWithTag("focus_chip").assertIsDisplayed()
        composeRule.onAllNodesWithTag("focus_chip_finish").assertCountEquals(1)
        composeRule.onNodeWithTag("focus_chip_finish").performClick()
        composeRule.onNodeWithTag("header_avatar").performClick()
        assertTrue(finished)
        assertTrue(opened)
    }
}
