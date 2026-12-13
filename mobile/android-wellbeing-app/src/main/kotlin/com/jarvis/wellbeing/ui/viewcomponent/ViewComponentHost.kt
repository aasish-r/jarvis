package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.jarvis.wellbeing.data.conversation.ChatUiState
import com.jarvis.wellbeing.data.conversation.ComponentKind
import com.jarvis.wellbeing.data.conversation.ConfirmationPayload
import com.jarvis.wellbeing.data.conversation.ViewComponent
import com.jarvis.wellbeing.data.conversation.ViewComponentRouting
import com.jarvis.wellbeing.data.conversation.viewComponentTaskItems

/**
 * The callbacks one rendered View Component may invoke. Grouped so the chat
 * screen wires them once and the router stays a pure dispatch on the component
 * id (ADR-0030).
 */
internal data class ViewComponentActions(
    val onCompleteTask: (componentId: String, taskId: String) -> Unit = { _, _ -> },
    val onOpenToday: () -> Unit = {},
    val onApproveConfirmation: (pendingActionId: String) -> Unit = {},
    val onCancelConfirmation: (pendingActionId: String) -> Unit = {},
    val onSummaryMessage: (text: String) -> Unit = {},
    val onOpenWeb: (path: String) -> Unit = {},
)

/**
 * Render one View Component in the thread (ADR-0030): the task list
 * and the confirmation natively, everything else as a [SummaryCard] built from
 * the server's summary (or the phone's default "Open on web").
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
        ComponentKind.Summary -> SummaryCard(
            summary = component.effectiveSummary,
            onMessage = actions.onSummaryMessage,
            onOpen = actions.onOpenWeb,
            modifier = modifier,
        )
    }
}
