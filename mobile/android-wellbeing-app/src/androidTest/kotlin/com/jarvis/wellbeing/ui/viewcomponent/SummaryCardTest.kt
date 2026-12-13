package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.jarvis.wellbeing.data.conversation.SummaryAction
import com.jarvis.wellbeing.data.conversation.ViewSummary
import com.jarvis.wellbeing.ui.theme.JarvisTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SummaryCardTest {
    @get:Rule
    val composeRule = createComposeRule()

    private fun render(
        summary: ViewSummary,
        onMessage: (String) -> Unit = {},
        onOpen: (String) -> Unit = {},
    ) {
        composeRule.setContent {
            JarvisTheme { SummaryCard(summary, onMessage, onOpen) }
        }
    }

    private val full = ViewSummary(
        title = "Weight trend",
        figure = "72.4 kg",
        line = "Down 0.6 kg this week",
        sparkline = listOf(73.0, 72.8, 72.4),
        actions = listOf(
            SummaryAction("Log weight", "message", "Log my weight "),
            SummaryAction("Open", "open", "/fitness"),
        ),
    )

    @Test
    fun rendersFigureLineAndActions() {
        render(full)
        composeRule.onNodeWithText("Weight trend").assertIsDisplayed()
        composeRule.onNodeWithTag("view_summary_figure").assertIsDisplayed()
        composeRule.onNodeWithTag("view_summary_line").assertIsDisplayed()
        composeRule.onNodeWithTag("view_summary_sparkline").assertIsDisplayed()
        composeRule.onNodeWithTag("view_summary_action_0").assertIsDisplayed()
        composeRule.onNodeWithTag("view_summary_action_1").assertIsDisplayed()
    }

    @Test
    fun actionClicksInvokeTheMatchingCallback() {
        val messages = mutableListOf<String>()
        val opened = mutableListOf<String>()
        render(full, { messages += it }, { opened += it })
        composeRule.onNodeWithTag("view_summary_action_0").performClick()
        composeRule.onNodeWithTag("view_summary_action_1").performClick()
        assertEquals(listOf("Log my weight "), messages)
        assertEquals(listOf("/fitness"), opened)
    }

    @Test
    fun sparklineNeedsAtLeastTwoPoints() {
        render(full.copy(sparkline = listOf(73.0)))
        composeRule.onNodeWithTag("view_summary").assertIsDisplayed()
        composeRule.onAllNodesWithTag("view_summary_sparkline").assertCountEquals(0)
    }
}
