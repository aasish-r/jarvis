package com.jarvis.wellbeing.ui.chat

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.conversation.ChatViewModel
import com.jarvis.wellbeing.data.conversation.ConversationClient
import com.jarvis.wellbeing.data.conversation.DaySource
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Stateful chat entry point: wires a [ChatViewModel] to the paired device token
 * read from `SharedPreferences("jarvis_wellbeing")`, exactly like
 * `TodayApi.java` reads it. The ViewModel survives configuration changes, so a
 * streaming turn keeps running across rotation.
 *
 * [onOpenToday] is the shell's navigation seam for the TaskList card's "View in
 * Today →" link (ADR-0030); it defaults to a no-op so a host that has not wired
 * it still renders the card.
 */
@Composable
fun ChatScreen(
    modifier: Modifier = Modifier,
    onOpenToday: () -> Unit = {},
) {
    val context = LocalContext.current
    val client = remember(context) { buildConversationClient(context) }
    val prefs = remember(context) {
        context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    }
    val daySource = remember(prefs) { todayDaySource(prefs) }
    val serverUrl = remember(prefs) {
        prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    }
    val openWebApp = remember(context, serverUrl) {
        { openInBrowser(context, serverUrl) }
    }
    val viewModel: ChatViewModel = viewModel(
        factory = ChatViewModel.factory(client = client, daySource = daySource),
    )
    val state by viewModel.state.collectAsState()

    ChatScreen(
        uiState = state,
        onDraftChange = viewModel::onDraftChange,
        onSend = viewModel::send,
        onStop = viewModel::stop,
        onRetry = viewModel::retry,
        onOpenBell = viewModel::openBell,
        onCloseBell = viewModel::closeBell,
        onApproveSuggestion = viewModel::approveSuggestion,
        onDismissSuggestion = viewModel::dismissSuggestion,
        onUndoAction = viewModel::undoAction,
        onSendPrompt = viewModel::sendPrompt,
        onCompleteTask = viewModel::completeTask,
        onOpenToday = onOpenToday,
        onAcceptPlanBlock = viewModel::acceptPlanBlock,
        onRejectPlanBlock = viewModel::rejectPlanBlock,
        onApproveConfirmation = viewModel::approveConfirmation,
        onCancelConfirmation = viewModel::rejectConfirmation,
        onAcceptJournalFallback = viewModel::acceptJournalFallback,
        onDismissJournalFallback = viewModel::dismissJournalFallback,
        onOpenWebApp = openWebApp,
        modifier = modifier,
    )
}

private fun buildConversationClient(context: Context): ConversationClient {
    // Same SharedPreferences file and keys TodayApi.java reads; the pairing
    // screen (#126) writes them.
    val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    val token = prefs.getString("device_token", "").orEmpty()
    return ConversationClient(baseUrl = serverUrl, deviceToken = token)
}

/** The fallback cards' "Open web app" action, opening the paired server URL. */
private fun openInBrowser(context: Context, url: String) {
    val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(intent) }
}

/**
 * Source the opening witness block from the device-today endpoint (mockup
 * A1/B1). A missing or unreadable day yields null, so the chat shows the
 * greeting-only empty state rather than failing.
 */
private fun todayDaySource(
    prefs: android.content.SharedPreferences,
): DaySource = DaySource {
    withContext(Dispatchers.IO) {
        runCatching {
            val payload = TodayApi.getToday(prefs)
            val now = OffsetDateTime.now(ZoneId.systemDefault())
            TodaySchedule.buildView(TodaySchedule.parse(payload), now)
        }.getOrNull()
    }
}
