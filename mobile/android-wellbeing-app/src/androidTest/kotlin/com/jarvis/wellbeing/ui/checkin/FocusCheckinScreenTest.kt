package com.jarvis.wellbeing.ui.checkin

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.jarvis.wellbeing.ui.theme.JarvisTheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** Renders the C1 layout directly, so the smoke test needs no network. */
@RunWith(AndroidJUnit4::class)
class FocusCheckinScreenTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val slot = FocusCheckin.Slot(
        id = "slot-1",
        title = "Deep work — API redesign",
        startsAt = "2026-10-03T13:00:00+00:00",
        endsAt = "2026-10-03T14:30:00+00:00",
        tasks = listOf(
            FocusCheckin.Task("t1", "Review existing API endpoints"),
            FocusCheckin.Task("t2", "Draft the Conversation schema"),
        ),
    )

    private fun render(onStart: () -> Unit = {}, onClose: () -> Unit = {}) {
        composeRule.setContent {
            JarvisTheme {
                FocusCheckinContent(
                    state = FocusCheckinUiState(loading = false, slot = slot),
                    onStartFocus = onStart,
                    onSnooze = {},
                    onClose = onClose,
                )
            }
        }
    }

    @Test
    fun showsTitleAndTasksWithoutMoodChips() {
        render()
        composeRule.onNodeWithTag("screen_focus_checkin").assertIsDisplayed()
        composeRule.onNodeWithText("Deep work — API redesign").assertIsDisplayed()
        composeRule.onNodeWithText("Review existing API endpoints").assertIsDisplayed()
        composeRule.onNodeWithText("How are you starting?").assertDoesNotExist()
        composeRule.onAllNodesWithTag("mood_steady").assertCountEquals(0)
        composeRule.onNodeWithTag("focus_start").assertIsDisplayed()
        composeRule.onNodeWithTag("focus_snooze").assertIsDisplayed()
    }

    @Test
    fun closeInvokesCallback() {
        var closed = false
        render(onClose = { closed = true })
        composeRule.onNodeWithTag("focus_checkin_close").performClick()
        assert(closed)
    }
}
