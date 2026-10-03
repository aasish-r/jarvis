package com.jarvis.wellbeing.ui.checkin

import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark
import java.time.ZoneId

/**
 * Full-screen focus check-in (mockup C1, #131), reached from the focus
 * notification deep-link. No tab chrome: eyebrow + Fraunces title + the slot's
 * tasks, a Fraunces-italic mood selector, then Start focus / Snooze 10 min.
 * Both actions post the answer into the Conversation and close.
 */
@Composable
fun FocusCheckinScreen(
    slotId: String,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val api = remember(context) { buildFocusCheckinApi(context) }
    val viewModel: FocusCheckinViewModel =
        viewModel(key = slotId, factory = FocusCheckinViewModel.factory(slotId, api))
    val state by viewModel.state.collectAsState()

    // Close once the answer is posted or the user dismisses.
    LaunchedEffect(state.done) {
        if (state.done) onClose()
    }

    FocusCheckinContent(
        state = state,
        onSelectMood = viewModel::selectMood,
        onStartFocus = viewModel::startFocus,
        onSnooze = viewModel::snooze,
        onClose = viewModel::dismiss,
        modifier = modifier,
    )
}

/** Stateless C1 layout, so the screen renders without a network round trip. */
@Composable
fun FocusCheckinContent(
    state: FocusCheckinUiState,
    onSelectMood: (FocusCheckin.Mood) -> Unit,
    onStartFocus: () -> Unit,
    onSnooze: () -> Unit,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val slot = state.slot
    val zone = remember { ZoneId.systemDefault() }

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 26.dp)
            .testTag("screen_focus_checkin"),
        verticalArrangement = Arrangement.Center,
    ) {
        Row(modifier = Modifier.fillMaxWidth()) {
            Spacer(Modifier.weight(1f))
            CloseButton(onClose = onClose)
        }

        if (slot != null) {
            Text(
                text = FocusCheckin.eyebrow(slot, zone).uppercase(),
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textMuted,
            )
            Spacer(Modifier.height(8.dp))
            Text(
                text = slot.title,
                style = MaterialTheme.typography.headlineMedium,
                color = tokens.textPrimary,
            )
            val tasks = FocusCheckin.taskTitles(slot)
            Spacer(Modifier.height(10.dp))
            Text(
                text = if (tasks.isEmpty()) {
                    "Ninety minutes with the pings off."
                } else {
                    "Ninety minutes with the pings off. The tasks you lined up:"
                },
                style = MaterialTheme.typography.bodyLarge,
                color = tokens.textSecondary,
            )
            if (tasks.isNotEmpty()) {
                Spacer(Modifier.height(14.dp))
                Column {
                    tasks.forEach { title -> TaskRow(title) }
                }
            }
        }

        Spacer(Modifier.height(22.dp))
        Text(
            text = "How are you starting?",
            style = MaterialTheme.typography.headlineSmall,
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FocusCheckin.Mood.entries.forEach { mood ->
                MoodChip(
                    mood = mood,
                    selected = state.mood == mood,
                    onClick = { onSelectMood(mood) },
                )
            }
        }

        Spacer(Modifier.height(26.dp))
        PrimaryButton(
            label = "Start focus",
            enabled = state.canAct,
            onClick = onStartFocus,
        )
        Spacer(Modifier.height(8.dp))
        GhostButton(
            label = "Snooze 10 min",
            enabled = state.canAct,
            onClick = onSnooze,
        )

        state.error?.let { message ->
            Spacer(Modifier.height(12.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.red,
            )
        }
    }
}

@Composable
private fun CloseButton(onClose: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .size(34.dp)
            .clip(JarvisPill)
            .clickable(role = Role.Button, onClick = onClose)
            .testTag("focus_checkin_close"),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "\u2715",
            style = MaterialTheme.typography.titleMedium,
            color = tokens.textDim,
        )
    }
}

@Composable
private fun TaskRow(title: String) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(5.dp)
                .clip(JarvisPill)
                .background(tokens.gold),
        )
        Spacer(Modifier.width(10.dp))
        Text(
            text = title,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textSecondary,
        )
    }
}

@Composable
private fun MoodChip(
    mood: FocusCheckin.Mood,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .clip(JarvisPill)
            .background(if (selected) tokens.goldPale else tokens.bgCard)
            .border(
                1.dp,
                if (selected) tokens.borderFocus else tokens.borderDefault,
                JarvisPill,
            )
            .selectable(selected = selected, role = Role.RadioButton, onClick = onClick)
            .padding(horizontal = 15.dp, vertical = 7.dp)
            .testTag("mood_${mood.name.lowercase()}"),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = mood.label,
            style = MaterialTheme.typography.bodyMedium.copy(
                fontFamily = MaterialTheme.typography.headlineSmall.fontFamily,
                fontStyle = FontStyle.Italic,
                fontWeight = FontWeight.Normal,
            ),
            color = if (selected) tokens.gold else tokens.textMuted,
        )
    }
}

@Composable
private fun PrimaryButton(
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .background(if (enabled) BgButtonPrimary else tokens.bgChip)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp)
            .testTag("focus_start"),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) TextOncardDark else tokens.textDisabled,
        )
    }
}

@Composable
private fun GhostButton(
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .border(1.dp, tokens.borderDefault, MaterialTheme.shapes.medium)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp)
            .testTag("focus_snooze"),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) tokens.textSecondary else tokens.textDisabled,
        )
    }
}

private fun buildFocusCheckinApi(context: Context): FocusCheckinApi {
    val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    val token = prefs.getString("device_token", "").orEmpty()
    return HttpFocusCheckinApi(baseUrl = serverUrl, deviceToken = token)
}
