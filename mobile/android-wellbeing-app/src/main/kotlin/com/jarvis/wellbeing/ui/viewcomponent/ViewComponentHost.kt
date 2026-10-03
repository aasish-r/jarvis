package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.ChatUiState
import com.jarvis.wellbeing.data.conversation.ComponentKind
import com.jarvis.wellbeing.data.conversation.ConfirmationPayload
import com.jarvis.wellbeing.data.conversation.DayPlan
import com.jarvis.wellbeing.data.conversation.ViewComponent
import com.jarvis.wellbeing.data.conversation.ViewComponentRouting
import com.jarvis.wellbeing.data.conversation.viewComponentTaskItems
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import org.json.JSONObject

/**
 * The callbacks one rendered View Component may invoke. Grouped so the chat
 * screen wires them once and the router stays a pure dispatch on the component
 * id (ADR-0030).
 */
internal data class ViewComponentActions(
    val onCompleteTask: (componentId: String, taskId: String) -> Unit = { _, _ -> },
    val onOpenToday: () -> Unit = {},
    val onAcceptPlanBlock: (componentId: String, messageId: String, index: Int, params: JSONObject) -> Unit =
        { _, _, _, _ -> },
    val onRejectPlanBlock: (messageId: String, index: Int) -> Unit = { _, _ -> },
    val onApproveConfirmation: (pendingActionId: String) -> Unit = {},
    val onCancelConfirmation: (pendingActionId: String) -> Unit = {},
    val onOpenWebApp: () -> Unit = {},
)

/**
 * Render one View Component in the thread (ADR-0030): the core three
 * (TaskList, Planner, Confirmation) natively, everything else as the quiet
 * fallback card. [messageId] keys the Planner's per-block state so two plans in
 * one thread do not collide.
 */
@Composable
internal fun ViewComponentHost(
    component: ViewComponent,
    messageId: String,
    uiState: ChatUiState,
    actions: ViewComponentActions,
    modifier: Modifier = Modifier,
) {
    when (ViewComponentRouting.kindOf(component.componentId)) {
        ComponentKind.TaskList -> TaskListCard(
            title = component.title.ifBlank { "Tasks" },
            tasks = viewComponentTaskItems(component.params),
            rowState = { uiState.taskRow(it) },
            onComplete = { actions.onCompleteTask(component.componentId, it) },
            onOpenToday = actions.onOpenToday,
            modifier = modifier,
        )
        ComponentKind.Planner -> PlannerCard(
            title = component.title.ifBlank { "Your day plan" },
            plan = DayPlan.from(component.params),
            blockState = { uiState.planBlock("$messageId:$it") },
            onAccept = { index ->
                DayPlan.from(component.params).createSlotParams(index)?.let { params ->
                    actions.onAcceptPlanBlock(component.componentId, messageId, index, params)
                }
            },
            onReject = { index -> actions.onRejectPlanBlock(messageId, index) },
            modifier = modifier,
        )
        ComponentKind.Confirmation -> {
            val payload = ConfirmationPayload.from(component.params)
            ConfirmationCard(
                payload = payload,
                state = uiState.confirmation(payload.pendingActionId),
                onApprove = { actions.onApproveConfirmation(payload.pendingActionId) },
                onCancel = { actions.onCancelConfirmation(payload.pendingActionId) },
                modifier = modifier,
            )
        }
        ComponentKind.Fallback -> FallbackCard(
            title = component.title,
            onOpenWebApp = actions.onOpenWebApp,
            modifier = modifier,
        )
    }
}

/**
 * The quiet fallback for every non-core component (mockup B5, ADR-0030): the
 * card names what it is, says the full view lives on the web for now, and
 * offers a single "Open web app" affordance. Never an error.
 */
@Composable
internal fun FallbackCard(
    title: String,
    onOpenWebApp: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    ViewComponentCard(
        accent = null,
        modifier = modifier.testTag("view_fallback"),
    ) {
        ViewComponentEyebrow(title.ifBlank { "View" })
        Text(
            text = "The full view lives on the web app for now.",
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textMuted,
        )
        CardFooter {
            Text(
                text = "Open web app",
                style = MaterialTheme.typography.labelMedium,
                color = tokens.gold,
                modifier = Modifier
                    .clickable(role = Role.Button, onClick = onOpenWebApp)
                    .padding(horizontal = 2.dp, vertical = 2.dp)
                    .testTag("view_fallback_open_web"),
            )
        }
    }
}