package com.jarvis.wellbeing.ui

import android.content.Context
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.jarvis.wellbeing.data.coaching.CoachingApiClient
import com.jarvis.wellbeing.data.coaching.CoachingCheckBack
import com.jarvis.wellbeing.data.coaching.CoachingSeedRequest
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.conversation.ConversationClient
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.ui.bell.PendingSuggestionsSheet
import com.jarvis.wellbeing.ui.bell.rememberBellState
import com.jarvis.wellbeing.ui.chat.ChatScreen
import com.jarvis.wellbeing.ui.coaching.CoachingDispositionSheet
import com.jarvis.wellbeing.ui.more.MoreScreen
import com.jarvis.wellbeing.ui.nav.JarvisBottomBar
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.nav.jarvisTabAt
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.today.TodayScreen
import kotlinx.coroutines.launch

/**
 * The 3-tab shell. Tab state is saved across rotation; #131 can swap the
 * `when` for a NavHost without touching [JarvisBottomBar].
 *
 * [initialTab] seeds the selected tab from a notification deep-link (#139);
 * null keeps Chat, the home tab, as the default.
 *
 * The bell is shell state (#190): one read, one badge and one agenda shared by
 * all three tabs, so they can never disagree. [seedCheckBackId] is the
 * coaching deep-link's check-back id (the suggestion id the seed route takes);
 * when present the shell moves to Chat and hands the request to the ViewModel.
 * There is no fourth tab and no coaching route.
 */
@Composable
fun JarvisApp(
    initialTab: JarvisTab? = null,
    seedCheckBackId: String? = null,
    onSeedHandled: () -> Unit = {},
) {
    val tokens = LocalJarvisTokens.current
    val context = LocalContext.current
    val prefs = remember(context) {
        context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    }
    val conversation = remember(prefs) { conversationClientFrom(prefs) }
    val coaching = remember(prefs) { CoachingApiClient.fromPrefs(prefs) }
    val bell = rememberBellState(pending = conversation, coaching = coaching)
    val scope = rememberCoroutineScope()

    var selectedIndex by rememberSaveable {
        mutableIntStateOf((initialTab ?: JarvisTab.Chat).ordinal)
    }
    val selected = jarvisTabAt(selectedIndex)

    // The one check-back Chat should open on first show.
    var chatSeed by remember { mutableStateOf<CoachingSeedRequest?>(null) }
    // The bell's Moved/Dropped reason sheet; null means the agenda is showing.
    var reasonTarget by remember { mutableStateOf<BellReasonRequest?>(null) }
    var reasonSaving by remember { mutableStateOf(false) }
    var reasonError by remember { mutableStateOf<String?>(null) }
    // The reason's one-line next step, shown inside the agenda after a write.
    var nextStep by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) { bell.refresh() }

    LaunchedEffect(seedCheckBackId) {
        val id = seedCheckBackId ?: return@LaunchedEffect
        selectedIndex = JarvisTab.Chat.ordinal
        // Await the read so a notification tap can find the row's metadata; a
        // cold start would otherwise race the agenda load.
        bell.reload()
        val suggestion = bell.items.firstOrNull { it.id == id }
        chatSeed = CoachingSeedRequest(
            suggestionId = id,
            checkBack = suggestion?.let(CoachingCheckBack::from),
        )
        onSeedHandled()
    }

    fun disposeFromBell(
        suggestion: PendingSuggestion,
        outcome: DispositionOutcome,
        reason: DispositionReason? = null,
        note: String? = null,
    ) {
        scope.launch {
            reasonSaving = true
            reasonError = null
            val result = bell.dispose(suggestion, outcome, reason, note)
            reasonSaving = false
            if (result == null) {
                val message = "Couldn't save that. The card is still here."
                reasonError = message
                bell.notify(message)
                return@launch
            }
            result.fold(
                onSuccess = { disposed ->
                    nextStep = disposed.nextStep.ifBlank { reason?.nextStep.orEmpty() }
                        .takeIf { it.isNotBlank() }
                    reasonTarget = null
                    bell.notify(null)
                },
                onFailure = {
                    val message = "Couldn't save that. The card is still here."
                    reasonError = message
                    bell.notify(message)
                },
            )
        }
    }

    Scaffold(
        containerColor = tokens.bgPage,
        bottomBar = {
            JarvisBottomBar(
                selected = selected,
                onSelect = { selectedIndex = it.ordinal },
            )
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            when (selected) {
                JarvisTab.Chat -> ChatScreen(
                    onOpenToday = { selectedIndex = JarvisTab.Today.ordinal },
                    badge = bell.badge,
                    onOpenBell = bell::openBell,
                    seed = chatSeed,
                    onSeedConsumed = { chatSeed = null },
                    onSeedRejected = { rejected ->
                        // Resolved or expired elsewhere: refresh the bell and drop it.
                        bell.drop(rejected)
                    },
                )

                JarvisTab.Today -> TodayScreen(
                    badge = bell.badge,
                    onOpenBell = bell::openBell,
                    onOpenChat = { selectedIndex = JarvisTab.Chat.ordinal },
                )

                JarvisTab.More -> MoreScreen(
                    badge = bell.badge,
                    onOpenBell = bell::openBell,
                )
            }
        }
    }

    if (bell.open && reasonTarget == null) {
        PendingSuggestionsSheet(
            suggestions = bell.items,
            nowMillis = System.currentTimeMillis(),
            resolving = bell.resolving,
            notice = bell.notice,
            nextStep = nextStep,
            onApprove = bell::approve,
            onDismiss = bell::dismiss,
            onClose = {
                bell.closeBell()
                nextStep = null
                reasonError = null
            },
            onSeed = { suggestion ->
                // Body tap opens the conversation; the sheet closes behind it.
                bell.closeBell()
                selectedIndex = JarvisTab.Chat.ordinal
                chatSeed = CoachingSeedRequest(
                    suggestionId = suggestion.id,
                    checkBack = CoachingCheckBack.from(suggestion),
                )
            },
            onResolveCoaching = { suggestion, outcome ->
                if (outcome == DispositionOutcome.Done) {
                    disposeFromBell(suggestion, outcome)
                } else {
                    reasonError = null
                    reasonTarget = BellReasonRequest(suggestion, outcome)
                }
            },
            onNotNow = bell::notNow,
            onTalkItThrough = {
                bell.closeBell()
                nextStep = null
                selectedIndex = JarvisTab.Chat.ordinal
            },
            onLater = { nextStep = null },
        )
    }

    reasonTarget?.let { target ->
        val outcome = target.outcome
        CoachingDispositionSheet(
            title = if (outcome == DispositionOutcome.Moved) {
                "Where did it move to?"
            } else {
                "Why is it dropped?"
            },
            pending = reasonSaving,
            error = reasonError,
            onDismiss = {
                reasonTarget = null
                reasonError = null
            },
            onSave = { reason, note ->
                disposeFromBell(target.suggestion, outcome, reason, note)
            },
        )
    }
}

/** The bell card whose reason sheet is open. */
private data class BellReasonRequest(
    val suggestion: PendingSuggestion,
    val outcome: DispositionOutcome,
)

/** The shell's device-token conversation client, read like the Chat screen does. */
private fun conversationClientFrom(
    prefs: android.content.SharedPreferences,
): ConversationClient {
    val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    val token = prefs.getString("device_token", "").orEmpty()
    return ConversationClient(baseUrl = serverUrl, deviceToken = token)
}
