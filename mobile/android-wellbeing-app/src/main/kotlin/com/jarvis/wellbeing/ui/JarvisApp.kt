package com.jarvis.wellbeing.ui

import android.content.Context
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.WellbeingSync
import com.jarvis.wellbeing.data.coaching.CoachingSeedRequest
import com.jarvis.wellbeing.data.finance.FINANCE_REVIEW
import com.jarvis.wellbeing.ui.chat.ChatScreen
import com.jarvis.wellbeing.ui.components.FocusChipState
import com.jarvis.wellbeing.ui.components.JarvisHeader
import com.jarvis.wellbeing.ui.focus.RunningFocus
import com.jarvis.wellbeing.ui.home.HomeRows
import com.jarvis.wellbeing.ui.home.HomeScreen
import com.jarvis.wellbeing.ui.more.DeviceSettingsSheet
import com.jarvis.wellbeing.ui.nav.JarvisBottomBar
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.nav.TabRequest
import com.jarvis.wellbeing.ui.nav.jarvisTabAt
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** A notification asked Chat to open one suggestion or check-back (#190, #536). */
data class SeedRequest(val suggestionId: String, val opensSuggestion: Boolean, val serial: Long)

/**
 * The shell (#577): one header (page title, device-settings avatar and, while
 * Focus runs, the one Focus chip with Finish) over two tabs, Jarvis first and
 * Home second. No bell and no More tab: phone-only settings sit in the sheet
 * behind the avatar.
 *
 * [tabRequest] is a notification tap's destination; every new request switches
 * tab, including a warm tap while the app is open (AC14). [seed] asks Chat to
 * open a suggestion or check-back.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun JarvisApp(
    tabRequest: TabRequest? = null,
    seed: SeedRequest? = null,
    onSeedHandled: () -> Unit = {},
) {
    val tokens = LocalJarvisTokens.current
    val context = LocalContext.current
    val prefs = remember(context) {
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
    }
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }

    var selectedIndex by rememberSaveable {
        mutableIntStateOf((tabRequest?.tab ?: JarvisTab.Jarvis).ordinal)
    }
    val selected = jarvisTabAt(selectedIndex)
    var settingsOpen by remember { mutableStateOf(false) }

    // Every request switches, not only the first composition's (AC14).
    LaunchedEffect(tabRequest) {
        tabRequest?.let { selectedIndex = it.tab.ordinal }
    }

    var chatSeed by remember { mutableStateOf<CoachingSeedRequest?>(null) }
    LaunchedEffect(seed) {
        val request = seed ?: return@LaunchedEffect
        selectedIndex = JarvisTab.Jarvis.ordinal
        chatSeed = CoachingSeedRequest(
            suggestionId = request.suggestionId,
            checkBack = null,
            type = if (request.opensSuggestion) FINANCE_REVIEW else null,
        )
        onSeedHandled()
    }

    // --- The running Focus chip (G5): read on resume and every minute. ------
    var running by remember { mutableStateOf<RunningFocus?>(null) }
    var finishing by remember { mutableStateOf(false) }
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }

    suspend fun refreshFocus() {
        val body = withContext(Dispatchers.IO) { runCatching { TodayApi.pauseContext(prefs) }.getOrNull() }
        // A failed read keeps what we knew; a successful one is the truth.
        if (body != null) running = RunningFocus.parse(body)
    }

    LifecycleResumeEffect(Unit) {
        val job = scope.launch {
            while (isActive) {
                refreshFocus()
                delay(60_000)
            }
        }
        onPauseOrDispose { job.cancel() }
    }
    // Both tabs share one header and one chip; switching tabs re-reads it so a
    // session started from chat shows on the Jarvis tab, not only on Home.
    LaunchedEffect(selected) { refreshFocus() }
    LaunchedEffect(running) {
        while (running != null) {
            nowMs = System.currentTimeMillis()
            delay(1_000)
        }
    }

    fun finishFocus() {
        val focus = running ?: return
        if (finishing) return
        finishing = true
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching { TodayApi.finishFocus(prefs, focus.slotId) }.isSuccess
            }
            finishing = false
            if (ok) {
                running = null
                snackbar.showSnackbar("Finished ${focus.title}")
            } else {
                snackbar.showSnackbar("Couldn't finish focus. Try again.")
                refreshFocus()
            }
        }
    }

    val focusChip = running?.let {
        FocusChipState(
            elapsed = RunningFocus.elapsedLabel(it.startedAtMs, nowMs),
            title = it.title,
            finishing = finishing,
        )
    }

    Scaffold(
        containerColor = tokens.bgPage,
        topBar = {
            JarvisHeader(
                title = when (selected) {
                    JarvisTab.Jarvis -> "Jarvis"
                    JarvisTab.Home -> JarvisTab.Home.label
                },
                large = selected == JarvisTab.Jarvis,
                avatarLetter = "J",
                onOpenSettings = { settingsOpen = true },
                focus = focusChip,
                onFinishFocus = ::finishFocus,
            )
        },
        bottomBar = {
            // Like a messaging app: the tab bar steps aside while the keyboard is up, so the
            // composer sits directly on the keyboard.
            if (!WindowInsets.isImeVisible) {
                JarvisBottomBar(
                    selected = selected,
                    onSelect = { selectedIndex = it.ordinal },
                )
            }
        },
        snackbarHost = { SnackbarHost(snackbar) },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                // Screens add imePadding(); only the keyboard height not already in innerPadding.
                .consumeWindowInsets(innerPadding),
        ) {
            when (selected) {
                JarvisTab.Jarvis -> ChatScreen(
                    onOpenToday = { selectedIndex = JarvisTab.Home.ordinal },
                    seed = chatSeed,
                    onSeedConsumed = { chatSeed = null },
                    onSeedRejected = { chatSeed = null },
                    onTurnSettled = { scope.launch { refreshFocus() } },
                )

                JarvisTab.Home -> HomeScreen(onMessage = { selectedIndex = JarvisTab.Jarvis.ordinal })
            }
        }
    }

    if (settingsOpen) {
        DeviceSettingsSheet(onDismiss = { settingsOpen = false })
    }
}
