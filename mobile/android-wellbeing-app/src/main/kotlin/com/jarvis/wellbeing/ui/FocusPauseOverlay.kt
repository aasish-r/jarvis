package com.jarvis.wellbeing.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.FocusPause
import com.jarvis.wellbeing.FocusPauseApi
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import com.jarvis.wellbeing.ui.theme.TextOncardDark
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The pause's two moments: asking why, then Jarvis's reply. */
enum class FocusPausePhase { ASK, SENDING, REPLIED }

/** Everything the pause card draws. */
data class FocusPauseUiState(
    val blockTitle: String,
    /** Null for a focus session, which has no end yet. */
    val minutesLeft: Int?,
    /** This week's change (the Weekly review behaviour), or null. */
    val change: String?,
    /** Up to three of the owner's own recent answers. */
    val shortcuts: List<String>,
    val appLabel: String,
    val openMinutes: Int,
    val voiceAvailable: Boolean,
    val answer: String = "",
    val phase: FocusPausePhase = FocusPausePhase.ASK,
    /** What the owner said, quoted above the reply. */
    val asked: String? = null,
    val reply: FocusPause.Reply? = null,
    val theme: String? = null,
)

/**
 * One pause, from "What pulled you here?" to the owner's choice.
 *
 * It holds the card's state, posts every outcome to `POST /api/mental/pause`
 * and hands the owner's choice to [Host] (the watcher service: go home, open
 * the app for a few minutes, open the planner, close the overlay). Back and
 * skip post in the background and never hold the owner up. An answer waits for
 * the reply; if it fails or is slow the card shows no reply line and the app
 * still opens.
 */
class FocusPauseSession(
    val pause: FocusPause.Decision.Pause,
    context: FocusPause.Context,
    voiceAvailable: Boolean,
    private val occurredAtMs: Long,
    private val api: FocusPauseApi?,
    private val scope: CoroutineScope,
    private val host: Host,
    private val io: CoroutineDispatcher = Dispatchers.IO,
) {
    interface Host {
        /** The pause is over: carry out [effect] and close the overlay. */
        fun finish(session: FocusPauseSession, effect: FocusPause.Effect)

        /** Hide the overlay and run the system speech recognizer. */
        fun startVoice(session: FocusPauseSession)
    }

    var state by mutableStateOf(
        FocusPauseUiState(
            blockTitle = pause.window.title,
            minutesLeft = pause.minutesLeft,
            change = context.change,
            shortcuts = context.shortcuts.take(3),
            appLabel = pause.app.label,
            openMinutes = context.openMinutes,
            voiceAvailable = voiceAvailable,
        ),
    )
        private set

    private var finished = false

    val packageName: String get() = pause.app.packageName

    /** The split the reply offered, if any. */
    val split: FocusPause.SplitTask? get() = state.reply?.split

    fun onAnswerChange(text: String) {
        if (state.phase != FocusPausePhase.ASK) return
        state = state.copy(answer = text.take(500))
    }

    fun submitAnswer() {
        val text = state.answer.trim()
        if (text.isEmpty()) return
        send(answer = text, shortcut = null)
    }

    fun submitShortcut(label: String) = send(answer = null, shortcut = label)

    fun startVoice() {
        if (state.phase != FocusPausePhase.ASK || !state.voiceAvailable) return
        host.startVoice(this)
    }

    /** The recognizer's words land in the field for the owner to check and send. */
    fun onVoiceResult(text: String?) {
        val words = text?.trim().orEmpty()
        if (words.isEmpty() || state.phase != FocusPausePhase.ASK) return
        val current = state.answer.trim()
        onAnswerChange(if (current.isEmpty()) words else "$current $words")
    }

    fun choose(choice: FocusPause.Choice) {
        if (finished) return
        val phase = state.phase
        // Back, skip and leaving are outcomes only before an answer is sent;
        // after one, the answer is the record and the reply's buttons move on.
        val allowed = when (choice) {
            FocusPause.Choice.BACK, FocusPause.Choice.SKIP -> phase == FocusPausePhase.ASK
            FocusPause.Choice.LEFT -> true
            FocusPause.Choice.BACK_TO_IT,
            FocusPause.Choice.OPEN,
            FocusPause.Choice.SPLIT,
            -> phase == FocusPausePhase.REPLIED
        }
        if (!allowed) return
        finished = true
        val effect = FocusPause.effectOf(choice).let {
            // Leaving once an answer is sent is not a second outcome.
            if (choice == FocusPause.Choice.LEFT && phase != FocusPausePhase.ASK) {
                it.copy(record = null)
            } else {
                it
            }
        }
        effect.record?.let { outcome -> post(outcome, answer = null, shortcut = null) }
        host.finish(this, effect)
    }

    private fun send(answer: String?, shortcut: String?) {
        if (state.phase != FocusPausePhase.ASK) return
        val asked = shortcut ?: answer
        state = state.copy(phase = FocusPausePhase.SENDING, asked = asked)
        scope.launch {
            val recorded = withContext(io) {
                runCatching {
                    api?.record(outcome("answered", answer, shortcut))
                }.getOrNull()
            }
            state = state.copy(
                phase = FocusPausePhase.REPLIED,
                reply = recorded?.reply,
                theme = recorded?.theme,
                openMinutes = recorded?.openMinutes ?: state.openMinutes,
            )
        }
    }

    private fun post(outcome: String, answer: String?, shortcut: String?) {
        val client = api ?: return
        scope.launch(io) {
            runCatching { client.record(outcome(outcome, answer, shortcut)) }
        }
    }

    private fun outcome(outcome: String, answer: String?, shortcut: String?) = FocusPause.Outcome(
        outcome = outcome,
        packageName = pause.app.packageName,
        timeBlockId = pause.window.timeBlockId,
        occurredAtMs = occurredAtMs,
        answer = answer,
        shortcut = shortcut,
    )
}

/** The pause over a tracked app, driven by [session]. */
@Composable
fun FocusPauseOverlay(session: FocusPauseSession) {
    FocusPauseCard(
        state = session.state,
        onAnswerChange = session::onAnswerChange,
        onSubmit = session::submitAnswer,
        onShortcut = session::submitShortcut,
        onVoice = session::startVoice,
        onChoose = session::choose,
    )
}

/**
 * The pause card (AC7, AC10): the block, the minutes left and this week's
 * change, then "What pulled you here?" with a free-text field, voice input and
 * up to three shortcuts, "Back to <block>" and "Skip and open". After an
 * answer: the reply, "Back to it", the optional split and "Open <app> for 5 min".
 */
@Composable
fun FocusPauseCard(
    state: FocusPauseUiState,
    onAnswerChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onShortcut: (String) -> Unit,
    onVoice: () -> Unit,
    onChoose: (FocusPause.Choice) -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .fillMaxSize()
            .background(Scrim)
            // The scrim swallows taps: the pause ends only through its buttons.
            // A gesture, not `clickable`: a click target here would merge the
            // whole card into one node for TalkBack (and for tests).
            .pointerInput(Unit) { detectTapGestures {} }
            .statusBarsPadding()
            .navigationBarsPadding()
            // The overlay window is not resized for the keyboard: lift the card
            // above it, or it hides the question, the answer and Send.
            .imePadding()
            .testTag("focus_pause"),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(10.dp)
                .clip(RoundedCornerShape(14.dp))
                .background(tokens.bgPage)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 22.dp, vertical = 22.dp),
        ) {
            Text(
                text = FocusPause.eyebrow(state.minutesLeft),
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("focus_pause_minutes"),
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = state.blockTitle,
                style = MaterialTheme.typography.headlineMedium,
                color = tokens.textPrimary,
                modifier = Modifier.testTag("focus_pause_block"),
            )
            state.change?.let { change ->
                Spacer(Modifier.height(12.dp))
                ChangeLine(change)
            }
            Spacer(Modifier.height(20.dp))
            if (state.phase == FocusPausePhase.REPLIED) {
                ReplyPart(state, onChoose)
            } else {
                AskPart(state, onAnswerChange, onSubmit, onShortcut, onVoice, onChoose)
            }
        }
    }
}

@Composable
private fun ChangeLine(change: String) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .testTag("focus_pause_change"),
    ) {
        Box(
            modifier = Modifier
                .padding(top = 3.dp)
                .width(2.dp)
                .height(30.dp)
                .background(tokens.gold),
        )
        Spacer(Modifier.width(10.dp))
        Column {
            Text(
                text = "THIS WEEK’S CHANGE",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            Spacer(Modifier.height(2.dp))
            Text(
                text = change,
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textSecondary,
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun AskPart(
    state: FocusPauseUiState,
    onAnswerChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onShortcut: (String) -> Unit,
    onVoice: () -> Unit,
    onChoose: (FocusPause.Choice) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val sending = state.phase == FocusPausePhase.SENDING
    Text(
        text = "What pulled you here?",
        style = MaterialTheme.typography.headlineLarge,
        color = tokens.textPrimary,
    )
    Spacer(Modifier.height(12.dp))
    Row(verticalAlignment = Alignment.CenterVertically) {
        TextField(
            value = state.answer,
            onValueChange = onAnswerChange,
            enabled = !sending,
            placeholder = {
                Text(
                    text = "In a few words",
                    style = MaterialTheme.typography.bodyLarge,
                    color = tokens.textDim,
                )
            },
            textStyle = MaterialTheme.typography.bodyLarge.copy(color = tokens.textPrimary),
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Sentences,
                imeAction = ImeAction.Send,
            ),
            keyboardActions = KeyboardActions(onSend = { onSubmit() }),
            colors = fieldColors(),
            modifier = Modifier
                .weight(1f)
                .testTag("focus_pause_answer"),
        )
        if (state.voiceAvailable) {
            Spacer(Modifier.width(8.dp))
            RoundIcon(
                icon = MicIcon,
                label = "Answer by voice",
                enabled = !sending,
                onClick = onVoice,
                testTag = "focus_pause_voice",
            )
        }
    }
    if (state.shortcuts.isNotEmpty()) {
        Spacer(Modifier.height(10.dp))
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            state.shortcuts.take(3).forEachIndexed { index, label ->
                ShortcutChip(
                    label = label,
                    enabled = !sending,
                    onClick = { onShortcut(label) },
                    testTag = "focus_pause_shortcut_$index",
                )
            }
        }
    }
    Spacer(Modifier.height(14.dp))
    if (sending) {
        Text(
            text = "Jarvis is thinking…",
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textMuted,
            modifier = Modifier.testTag("focus_pause_sending"),
        )
        Spacer(Modifier.height(14.dp))
    } else if (state.answer.isNotBlank()) {
        GoldButton(label = "Send", onClick = onSubmit, testTag = "focus_pause_send")
        Spacer(Modifier.height(8.dp))
    }
    DarkButton(
        label = FocusPause.backLabel(state.blockTitle),
        enabled = !sending,
        onClick = { onChoose(FocusPause.Choice.BACK) },
        testTag = "focus_pause_back",
    )
    Spacer(Modifier.height(8.dp))
    QuietButton(
        label = "Skip and open",
        enabled = !sending,
        onClick = { onChoose(FocusPause.Choice.SKIP) },
        testTag = "focus_pause_skip",
    )
}

@Composable
private fun ReplyPart(state: FocusPauseUiState, onChoose: (FocusPause.Choice) -> Unit) {
    val tokens = LocalJarvisTokens.current
    state.asked?.let { asked ->
        Text(
            text = "“$asked”",
            style = MaterialTheme.typography.bodyLarge.copy(fontStyle = FontStyle.Italic),
            color = tokens.textMuted,
            modifier = Modifier.testTag("focus_pause_asked"),
        )
        Spacer(Modifier.height(12.dp))
    }
    val reply = state.reply
    if (reply != null) {
        Column(modifier = Modifier.testTag("focus_pause_reply")) {
            if (reply.headline.isNotEmpty()) {
                Text(
                    text = reply.headline,
                    style = MaterialTheme.typography.headlineLarge,
                    color = tokens.textPrimary,
                )
            }
            if (reply.body.isNotEmpty()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = reply.body,
                    style = MaterialTheme.typography.bodyLarge,
                    color = tokens.textSecondary,
                )
            }
        }
        Spacer(Modifier.height(18.dp))
    } else {
        state.theme?.let { theme ->
            Text(
                text = "Noted under “$theme”.",
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textMuted,
                modifier = Modifier.testTag("focus_pause_theme"),
            )
            Spacer(Modifier.height(18.dp))
        }
    }
    DarkButton(
        label = "Back to it",
        enabled = true,
        onClick = { onChoose(FocusPause.Choice.BACK_TO_IT) },
        testTag = "focus_pause_back_to_it",
    )
    reply?.split?.let { split ->
        Spacer(Modifier.height(8.dp))
        OutlineButton(
            label = FocusPause.splitLabel(split.taskTitle),
            onClick = { onChoose(FocusPause.Choice.SPLIT) },
            testTag = "focus_pause_split",
        )
    }
    Spacer(Modifier.height(8.dp))
    QuietButton(
        label = FocusPause.openLabel(state.appLabel, state.openMinutes),
        enabled = true,
        onClick = { onChoose(FocusPause.Choice.OPEN) },
        testTag = "focus_pause_open",
    )
}

// --- The rationale screen (More › pause setup) ------------------------------

/**
 * The plain rationale for the two things the pause needs on this phone: Usage
 * access (to see which app is opened) and Display over other apps (to show the
 * pause). Each row opens the matching system screen; nothing is asked before
 * the owner taps.
 */
@Composable
fun FocusPauseSetupScreen(
    usageGranted: Boolean,
    overlayGranted: Boolean,
    onAllowUsage: () -> Unit,
    onAllowOverlay: () -> Unit,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .statusBarsPadding()
            .navigationBarsPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 26.dp, vertical = 24.dp)
            .testTag("screen_focus_pause_setup"),
    ) {
        Text(
            text = "JARVIS FOR ANDROID",
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textMuted,
        )
        Spacer(Modifier.height(6.dp))
        Text(
            text = "Pause during focus",
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(12.dp))
        Text(
            text = "While a focus block is running, opening an app you track shows a short " +
                "pause over it. It asks what pulled you there, and Jarvis suggests one next " +
                "step. You can always skip and open the app.",
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textSecondary,
        )
        Spacer(Modifier.height(10.dp))
        Text(
            text = "Outside focus nothing pauses and nothing is asked. Which apps pause is set " +
                "in Jarvis Settings on the web.",
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textMuted,
        )
        Spacer(Modifier.height(22.dp))
        PermissionRow(
            title = "Usage access",
            why = "To see which app you open.",
            granted = usageGranted,
            onAllow = onAllowUsage,
            testTag = "pause_setup_usage",
        )
        Spacer(Modifier.height(10.dp))
        PermissionRow(
            title = "Display over other apps",
            why = "To show the pause over the app.",
            granted = overlayGranted,
            onAllow = onAllowOverlay,
            testTag = "pause_setup_overlay",
        )
        Spacer(Modifier.height(26.dp))
        DarkButton(label = "Done", enabled = true, onClick = onClose, testTag = "pause_setup_done")
    }
}

@Composable
private fun PermissionRow(
    title: String,
    why: String,
    granted: Boolean,
    onAllow: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard, RoundedCornerShape(8.dp))
            .border(1.dp, tokens.borderDefault, RoundedCornerShape(8.dp))
            .padding(horizontal = 14.dp, vertical = 12.dp)
            .testTag(testTag),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(text = title, style = MaterialTheme.typography.titleMedium, color = tokens.textPrimary)
            Spacer(Modifier.height(2.dp))
            Text(text = why, style = MaterialTheme.typography.bodyMedium, color = tokens.textMuted)
        }
        Spacer(Modifier.width(10.dp))
        if (granted) {
            Text(
                text = "Allowed",
                style = MaterialTheme.typography.labelLarge,
                color = tokens.textDim,
                modifier = Modifier.testTag("${testTag}_allowed"),
            )
        } else {
            Box(
                modifier = Modifier
                    .clip(JarvisPill)
                    .background(BgButtonPrimary)
                    .clickable(role = Role.Button, onClick = onAllow)
                    .padding(horizontal = 14.dp, vertical = 7.dp)
                    .testTag("${testTag}_allow"),
            ) {
                Text(text = "Allow", style = MaterialTheme.typography.labelLarge, color = TextOncardDark)
            }
        }
    }
}

// --- Pieces -------------------------------------------------------------------

@Composable
private fun DarkButton(label: String, enabled: Boolean, onClick: () -> Unit, testTag: String) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .background(if (enabled) BgButtonPrimary else tokens.bgChip)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 13.dp, horizontal = 12.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) TextOncardDark else tokens.textDisabled,
            maxLines = 1,
        )
    }
}

@Composable
private fun GoldButton(label: String, onClick: () -> Unit, testTag: String) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .background(tokens.gold)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(vertical = 13.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(text = label, style = MaterialTheme.typography.labelLarge, color = TextOncardDark)
    }
}

@Composable
private fun OutlineButton(label: String, onClick: () -> Unit, testTag: String) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .border(1.dp, tokens.borderFocus, MaterialTheme.shapes.medium)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp, horizontal = 12.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(text = label, style = MaterialTheme.typography.labelLarge, color = tokens.textPrimary)
    }
}

@Composable
private fun QuietButton(label: String, enabled: Boolean, onClick: () -> Unit, testTag: String) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .border(1.dp, tokens.borderDefault, MaterialTheme.shapes.medium)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp, horizontal = 12.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) tokens.textSecondary else tokens.textDisabled,
        )
    }
}

@Composable
private fun ShortcutChip(label: String, enabled: Boolean, onClick: () -> Unit, testTag: String) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .clip(JarvisPill)
            .background(tokens.bgCard)
            .border(1.dp, tokens.borderDefault, JarvisPill)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 7.dp)
            .testTag(testTag),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium.copy(
                fontFamily = MaterialTheme.typography.headlineSmall.fontFamily,
                fontStyle = FontStyle.Italic,
            ),
            color = tokens.textSecondary,
        )
    }
}

@Composable
private fun RoundIcon(
    icon: ImageVector,
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .size(46.dp)
            .clip(JarvisPill)
            .background(tokens.goldPale)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { contentDescription = label }
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = if (enabled) tokens.textPrimary else tokens.textDisabled,
            modifier = Modifier.size(22.dp),
        )
    }
}

@Composable
private fun fieldColors() = TextFieldDefaults.colors(
    focusedContainerColor = LocalJarvisTokens.current.bgEdit,
    unfocusedContainerColor = LocalJarvisTokens.current.bgEdit,
    disabledContainerColor = LocalJarvisTokens.current.bgChip,
    focusedIndicatorColor = LocalJarvisTokens.current.borderFocus,
    unfocusedIndicatorColor = LocalJarvisTokens.current.borderDefault,
    focusedTextColor = LocalJarvisTokens.current.textPrimary,
    unfocusedTextColor = LocalJarvisTokens.current.textPrimary,
    cursorColor = LocalJarvisTokens.current.gold,
)

/** Material's "mic" glyph; the bundled icon set has no microphone. */
private val MicIcon: ImageVector = ImageVector.Builder(
    name = "Mic",
    defaultWidth = 24.dp,
    defaultHeight = 24.dp,
    viewportWidth = 24f,
    viewportHeight = 24f,
).addPath(
    pathData = PathParser().parsePathString(
        "M12,14c1.66,0 2.99,-1.34 2.99,-3L15,5c0,-1.66 -1.34,-3 -3,-3S9,3.34 9,5v6" +
            "c0,1.66 1.34,3 3,3zM17.3,11c0,3 -2.54,5.1 -5.3,5.1S6.7,14 6.7,11L5,11" +
            "c0,3.41 2.72,6.23 6,6.72L11,21h2v-3.28c3.28,-0.48 6,-3.3 6,-6.72h-1.7z",
    ).toNodes(),
    fill = SolidColor(Color.Black),
).build()
